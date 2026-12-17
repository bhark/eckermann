"""Supervise a parallel action and copy model directly from verified desktop demonstrations."""

import argparse
import copy
import math
import os
import random
import time
from collections import Counter

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from workflow_data import records
from workflow_small import ACTIONS, BUCKETS, FEATURES, LENGTH, VOCAB, labels, tokens
from workflow_sources import WORK


class Attention(nn.Module):
    def __init__(self, size, heads=4):
        super().__init__()
        self.heads = heads
        self.depth = size // heads
        self.query = nn.Linear(size, size)
        self.key = nn.Linear(size, size)
        self.value = nn.Linear(size, size)
        self.project = nn.Linear(size, size)
        self.norm = nn.LayerNorm(size)
        self.feed = nn.Sequential(nn.Linear(size, size * 3), nn.GELU(), nn.Linear(size * 3, size))
        self.output = nn.LayerNorm(size)

    def forward(self, query, context, mask):
        def split(x):
            return x.reshape(x.shape[0], x.shape[1], self.heads, self.depth).transpose(1, 2)

        q, k, v = split(self.query(query)), split(self.key(context)), split(self.value(context))
        weights = (q @ k.transpose(-2, -1)) * (self.depth**-0.5)
        values = weights.masked_fill(mask[:, None, None, :], -1e4).softmax(-1) @ v
        state = self.norm(query + self.project(values.transpose(1, 2).flatten(2)))
        return self.output(state + self.feed(state))


class Policy(nn.Module):
    def __init__(self, size=96):
        super().__init__()
        self.lexicon = nn.Embedding(BUCKETS + 1, size, padding_idx=0)
        self.role = nn.Embedding(4, size)
        self.position = nn.Embedding(34, size)
        self.features = nn.Linear(FEATURES - 3, size)
        self.norm = nn.LayerNorm(size)
        self.neighbors = nn.Conv1d(size, size, 5, padding=2)
        self.encoder = nn.ModuleList(Attention(size) for _ in range(2))
        self.queries = nn.Parameter(torch.randn(1, ACTIONS, size))
        self.decoder = nn.ModuleList(Attention(size) for _ in range(2))
        self.classify = nn.Linear(size, len(VOCAB))
        self.pointers = nn.ModuleList(nn.Linear(size, size) for _ in range(2))
        self.scale = size**-0.5

    def forward(self, features):
        words, roles, pos = (features[:, :, i].long() for i in range(3))
        mask = roles == 0
        if self.training:
            words = words.masked_fill(torch.rand_like(features[:, :, 0]) < 0.08, 0)
        base = self.lexicon(words) + self.role(roles) * 0.5 + self.position(pos) * 0.35
        state = self.norm(base + self.features(features[:, :, 3:]) * 2)
        state = state + self.neighbors(
            state.masked_fill(mask[:, :, None], 0).transpose(1, 2)
        ).transpose(1, 2)
        for layer in self.encoder:
            state = layer(state, state, mask)
        actions = self.queries.expand(features.shape[0], -1, -1)
        for layer in self.decoder:
            actions = layer(actions, state, mask)
        return (
            self.classify(actions),
            *[
                ((projection(actions) @ state.transpose(1, 2)) * self.scale).masked_fill(
                    mask[:, None, :], -1e4
                )
                for projection in self.pointers
            ],
        )


class Inference(nn.Module):
    def __init__(self, policy):
        super().__init__()
        self.policy = policy

    def forward(self, features):
        return tuple(v.softmax(-1) for v in self.policy(features))


def dataset(args, validation, device):
    tensors, targets, groups = [], [], []
    missing = Counter()
    data = records(
        args.pages,
        args.recent,
        args.rich,
        validation,
        refreshed=args.refreshed,
        augment=args.augment,
        dictated=args.dictated,
    )
    if args.contrasts and not validation:
        from workflow_contrasts import contrasted

        data = contrasted(data, args.seed)
    for _, row in data:
        words, x = tokens(row["request"], row["recent"][-350:], row["screen"])
        try:
            y = labels(row["steps"], words)
        except ValueError:
            missing[row["group"]] += 1
            continue
        tensors.append(x)
        targets.append(y)
        groups.append(row["group"])
    lengths = [len(t) for t in tensors]
    x = np.zeros((len(tensors), max(lengths), FEATURES), dtype=np.float32)
    for i, t in enumerate(tensors):
        x[i, : len(t)] = t
    print(
        "validation" if validation else "training",
        len(x),
        x.shape[1],
        "unrepresentable",
        dict(missing),
    )
    return (
        torch.from_numpy(x).to(device),
        torch.from_numpy(np.stack(targets)).to(device),
        lengths,
        groups,
    )


def batches(data, batch, shuffle=False):
    x, y, lengths, _ = data
    order = list(range(len(x)))
    if shuffle:
        random.shuffle(order)
    order.sort(key=lambda i: lengths[i] // 32)
    chunks = [order[i : i + batch] for i in range(0, len(order), batch)]
    if shuffle:
        random.shuffle(chunks)
    for group in chunks:
        indices = torch.tensor(group, device=x.device)
        length = max(lengths[i] for i in group)
        yield x[indices, :length], y[indices], group


def loss(outputs, target):
    # Avoid NaN for batches with no copy labels.
    return sum(
        F.cross_entropy(out.flatten(0, 1), y.flatten(), reduction="sum")
        / (y != -100).sum().clamp_min(1)
        for out, y in zip(outputs, target.unbind(-1))
    )


@torch.no_grad()
def evaluate(model, data, batch):
    model.eval()
    correct = Counter()
    total = Counter(data[3])
    for x, y, group in batches(data, batch):
        outputs = model(x)
        predictions = torch.stack([o.argmax(-1) for o in outputs], dim=-1)
        matches = ((predictions == y) | (y == -100)).flatten(1).all(1).tolist()
        for ok, i in zip(matches, group):
            correct[data[3][i]] += ok
    fractions = {k: round(correct[k] / total[k], 3) for k in sorted(total)}
    print("exact", correct.total(), total.total(), fractions)
    return sum(correct[k] / total[k] for k in total) / len(total)


def export(model, name):
    import onnxruntime as rt

    path = WORK / (name + ".onnx")
    temporary = path.with_suffix(".tmp")
    model = Inference(model.cpu().eval()).eval()
    x = torch.zeros(1, 30, FEATURES)
    x[:, :, 1] = 1
    torch.onnx.export(
        model,
        x,
        temporary,
        input_names=["features"],
        output_names=["actions", "starts", "ends"],
        dynamic_axes={"features": {0: "batch", 1: "tokens"}},
        dynamo=False,
        opset_version=17,
    )
    opts = rt.SessionOptions()
    opts.intra_op_num_threads = 1
    session = rt.InferenceSession(str(temporary), opts, providers=["CPUExecutionProvider"])
    for length in (4, 65, LENGTH):
        x = torch.ones(1, length, FEATURES)
        outputs = session.run(None, {"features": x.numpy()})
        for pred, actual in zip(model(x), outputs):
            np.testing.assert_allclose(pred.detach().numpy(), actual, rtol=1e-4, atol=2e-5)
    temporary.replace(path)
    print("exported", path, path.stat().st_size)


def main(args):
    torch.set_num_threads(min(args.threads, int(os.environ.get("OMP_THREAD_LIMIT", args.threads))))
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    torch.set_float32_matmul_precision("high")
    start = time.monotonic()
    device = torch.device(args.device)
    train = dataset(args, False, device)
    val = dataset(args, True, device)
    model = Policy().to(device)
    print("parameters", sum(p.numel() for p in model.parameters()))
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(
        optimizer,
        max_lr=args.lr,
        epochs=args.epochs,
        steps_per_epoch=math.ceil(len(train[0]) / args.batch),
        pct_start=0.1,
    )
    best = -1
    for epoch in range(args.epochs):
        model.train()
        train_loss = []
        for x, y, _ in batches(train, args.batch, True):
            optimizer.zero_grad(set_to_none=True)
            out = model(x)
            value = loss(out, y)
            value.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            train_loss.append(value.detach())
            if len(train_loss) % 400 == 0:
                print(
                    "batch",
                    epoch + 1,
                    len(train_loss),
                    round(time.monotonic() - start, 1),
                    flush=True,
                )
        print(epoch + 1, round(time.monotonic() - start, 1), float(torch.stack(train_loss).mean()))
        score = evaluate(model, val, args.batch)
        if score > best:
            best, chosen = score, copy.deepcopy(model).cpu()
            print("best", round(best, 5))
            if args.device == "cpu" and epoch in (3, 7, 11):
                export(chosen, args.name + "-partial")
    export(chosen, args.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--contrasts", action="store_true")
    p.add_argument("--refreshed", action="store_true")
    p.add_argument("--augment", action="store_true")
    p.add_argument("--name", default="small-pilot")
    p.add_argument("--pages", type=int, default=200)
    p.add_argument("--dictated", type=int, default=0)
    p.add_argument("--rich", type=int, default=100)
    p.add_argument("--recent", type=int, default=80)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--batch", type=int, default=96)
    p.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    a = p.parse_args()
    if not a.name.startswith("small-") or not a.name.replace("-", "").isalnum():
        p.error("Expected small- followed by a model name")
    os.umask(0o077)
    main(a)
