"""Supervise a parallel action and copy model directly from verified desktop demonstrations."""

import argparse
import copy
import hashlib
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
    def __init__(self, size=96, contextual=False):
        super().__init__()
        self.lexicon = nn.Embedding(BUCKETS + 1, size, padding_idx=0)
        self.language = None
        if contextual:
            from workflow_features import DIM

            self.language = nn.Sequential(nn.LayerNorm(DIM), nn.Dropout(0.1), nn.Linear(DIM, size))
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

    def forward(self, features, language=None):
        words, roles, pos = (features[:, :, i].long() for i in range(3))
        mask = roles == 0
        if self.training:
            words = words.masked_fill(torch.rand_like(features[:, :, 0]) < 0.08, 0)
        base = self.lexicon(words) + self.role(roles) * 0.5 + self.position(pos) * 0.35
        if self.language is not None:
            prefix = self.language(language)
            base = base + F.pad(prefix, (0, 0, 0, features.shape[1] - prefix.shape[1])) * (
                roles == 1
            ).unsqueeze(2)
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
    def __init__(self, policy, copy_check=None):
        super().__init__()
        self.policy = policy
        self.copy_check = copy_check

    def forward(self, features, language=None):
        outputs = tuple(v.softmax(-1) for v in self.policy(features, language))
        if self.copy_check is not None:
            return (*outputs, self.copy_check(language).squeeze(-1).sigmoid())
        return outputs


def dataset(args, validation, device):
    tensors, targets, groups = [], [], []
    missing = Counter()
    requests = []
    data = records(
        args.pages,
        args.recent,
        args.rich,
        validation,
        refreshed=args.refreshed,
        augment=args.augment,
        dictated=args.dictated,
        sections=args.sections,
        paraphrases=args.paraphrases,
    )
    if args.contrasts and not validation:
        from workflow_contrasts import contrasted

        data = contrasted(data, args.seed)
    if args.repairs and not validation:
        from workflow_repairs import extras

        data = extras(data, rehearsal=True)
    for _, row in data:
        words, x = tokens(row["request"], row["recent"][-350:], row["screen"])
        try:
            y = labels(row["steps"], words)
        except ValueError:
            missing[row["group"]] += 1
            continue
        requests.append(row["request"])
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
    table = None
    if args.contextual:
        from workflow_features import prepare

        hidden = prepare(requests, args.threads)
        positions = {}
        values = [np.zeros_like(next(iter(hidden.values()))[:1])]
        offset = 1
        for text, value in hidden.items():
            positions[text] = (offset, len(value))
            offset += len(value)
            values.append(value)
        indices = [positions[t] for t in requests]
        table = torch.from_numpy(np.concatenate(values)).to(device), indices
    return (
        torch.from_numpy(x).to(device),
        torch.from_numpy(np.stack(targets)).to(device),
        lengths,
        groups,
        table,
    )


def batches(data, batch, shuffle=False):
    x, y, lengths, _, table = data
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
        inputs = (x[indices, :length],)
        if table is not None:
            lookup, mapping = table
            offsets, widths = zip(*(mapping[i] for i in group))
            column = torch.arange(max(widths), device=x.device)
            positions = torch.tensor(offsets, device=x.device)[:, None] + column
            positions.masked_fill_(column >= torch.tensor(widths, device=x.device)[:, None], 0)
            inputs += (lookup[positions].float(),)
        yield inputs, y[indices], group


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
        outputs = model(*x)
        predictions = torch.stack([o.argmax(-1) for o in outputs], dim=-1)
        matches = ((predictions == y) | (y == -100)).flatten(1).all(1).tolist()
        for ok, i in zip(matches, group):
            correct[data[3][i]] += ok
    fractions = {k: round(correct[k] / total[k], 3) for k in sorted(total)}
    print("exact", correct.total(), total.total(), fractions)
    return sum(correct[k] / total[k] for k in total) / len(total)


def export(model, name, copy_check=None):
    import onnxruntime as rt

    path = WORK / (name + ".onnx")
    temporary = path.with_suffix(".tmp")
    model = Inference(model.cpu().eval(), copy_check).eval()
    names = ["features"]
    outputs = ["actions", "starts", "ends"]
    axes = {"features": {0: "batch", 1: "tokens"}}
    if model.policy.language is not None:
        names.append("language")
        axes["language"] = {0: "batch", 1: "request"}
    if copy_check is not None:
        outputs.append("replacement")
        axes["replacement"] = axes["language"]

    def sample(length):
        features = torch.ones(1, length, FEATURES)
        if len(names) == 1:
            return (features,)
        from workflow_features import DIM

        features[:, length // 2 :, 1] = 3
        return features, torch.randn(1, length // 2, DIM)

    torch.onnx.export(
        model,
        sample(30),
        temporary,
        input_names=names,
        output_names=outputs,
        dynamic_axes=axes,
        dynamo=False,
        opset_version=17,
    )
    opts = rt.SessionOptions()
    opts.intra_op_num_threads = 1
    session = rt.InferenceSession(str(temporary), opts, providers=["CPUExecutionProvider"])
    for length in (4, 65, LENGTH):
        x = sample(length)
        outputs = session.run(None, {k: t.numpy() for k, t in zip(names, x)})
        for pred, actual in zip(model(*x), outputs):
            if not np.isfinite(actual).all():
                raise ValueError("Invalid exported predictions")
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
    model = Policy(contextual=args.contextual).to(device)
    if args.initial:
        parent = WORK / (args.initial + ".pt")
        snapshot = torch.load(parent, map_location="cpu", weights_only=True)
        if snapshot["recipe"]["vocabulary"] != VOCAB:
            raise ValueError("Incompatible action vocabulary")
        model.load_state_dict(snapshot["chosen"])
        del snapshot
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
    first_epoch = 0
    if args.checkpoint:
        if device.type != "cpu":
            raise ValueError("Checkpoints require CPU training")
        checkpoint = WORK / (args.name + ".pt")
        recipe = vars(args).copy()
        if not args.repairs:
            recipe.pop("repairs")
        if not args.initial:
            recipe.pop("initial")
        else:
            with parent.open("rb") as f:
                recipe["base_digest"] = hashlib.file_digest(f, "sha256").hexdigest()
        recipe["vocabulary"] = VOCAB
        digest = hashlib.sha256()
        for data in (train, val):
            for tensor in data[:2]:
                digest.update(memoryview(tensor.numpy()))
            if data[4]:
                digest.update(memoryview(data[4][0].numpy()))
        recipe["data"] = digest.hexdigest()
        if checkpoint.exists():
            bundle = torch.load(checkpoint, map_location="cpu", weights_only=True)
            if bundle["recipe"] != recipe:
                raise ValueError("Recipe or input data changed, choose another name")
            best, first_epoch = bundle["score"], bundle["epoch"]
            model.load_state_dict(bundle["state"])
            chosen = copy.deepcopy(model)
            chosen.load_state_dict(bundle["chosen"])
            optimizer.load_state_dict(bundle["optimizer"])
            scheduler.load_state_dict(bundle["scheduler"])
            random.setstate(bundle["random"])
            torch.set_rng_state(bundle["torch"])
            print("continuing after", first_epoch, flush=True)
    for epoch in range(first_epoch, args.epochs):
        model.train()
        train_loss = []
        for x, y, _ in batches(train, args.batch, True):
            optimizer.zero_grad(set_to_none=True)
            out = model(*x)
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
            with torch.random.fork_rng(devices=[]):
                export(chosen, args.name + "-partial")
        if args.checkpoint:
            tmp = checkpoint.with_suffix(".pt.tmp")
            torch.save(
                dict(
                    recipe=recipe,
                    score=best,
                    epoch=epoch + 1,
                    chosen=chosen.state_dict(),
                    state=model.state_dict(),
                    optimizer=optimizer.state_dict(),
                    scheduler=scheduler.state_dict(),
                    random=random.getstate(),
                    torch=torch.get_rng_state(),
                ),
                tmp,
            )
            tmp.replace(checkpoint)
    export(chosen, args.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument(
        "--checkpoint",
        action="store_true",
        help="Save and resume the CPU training state between epochs",
    )
    p.add_argument("--repairs", action="store_true")
    p.add_argument("--initial", help="Initialize from a saved CPU training run")
    p.add_argument("--contextual", action="store_true")
    p.add_argument("--contrasts", action="store_true")
    p.add_argument("--refreshed", action="store_true")
    p.add_argument("--augment", action="store_true")
    p.add_argument("--name", default="small-pilot")
    p.add_argument("--pages", type=int, default=200)
    p.add_argument("--dictated", type=int, default=0)
    p.add_argument("--rich", type=int, default=100)
    p.add_argument("--paraphrases", action="store_true")
    p.add_argument("--sections", type=int, default=0)
    p.add_argument("--recent", type=int, default=80)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--batch", type=int, default=96)
    p.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    a = p.parse_args()
    if not a.name.startswith("small-") or not a.name.replace("-", "").isalnum():
        p.error("Expected small- followed by a model name")
    if a.initial and (
        a.name == a.initial
        or not a.initial.startswith("small-")
        or not a.initial.replace("-", "").isalnum()
    ):
        p.error("Expected a distinct small model checkpoint")
    os.umask(0o077)
    main(a)
