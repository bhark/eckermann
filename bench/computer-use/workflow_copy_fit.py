"""Learn which words the speaker wants inserted, without seeing the document or the plan."""

import argparse
import os

import numpy as np
import torch
from torch import nn

from workflow_contrasts import contrasted
from workflow_data import records
from workflow_features import DIM, prepare
from workflow_small import VOCAB, roles
from workflow_small_fit import Policy, export
from workflow_sources import WORK


def examples(validation):
    data = records(
        2100,
        1200,
        1200,
        validation,
        refreshed=True,
        augment=True,
        dictated=2000,
        sections=1000,
        paraphrases=True,
    )
    if not validation:
        data = contrasted(data, 237)
    targets = {}
    for _, row in data:
        text = row["request"]
        y = roles(text, row["steps"])
        if targets.setdefault(text, y) != y:
            targets[text] = None
    return {text: y for text, y in targets.items() if y}


class RoleCheck(nn.Module):
    def __init__(self):
        super().__init__()
        self.project = nn.Sequential(nn.LayerNorm(DIM), nn.Dropout(0.25), nn.Linear(DIM, 48))
        self.context = nn.Linear(48 * 5, 64)
        self.score = nn.Sequential(nn.GELU(), nn.Linear(64, 1))

    def forward(self, language):
        projected = self.project(language)
        if not torch.onnx.is_in_onnx_export():
            projected = projected.masked_fill((language == 0).all(-1, keepdim=True), 0)
        padded = nn.functional.pad(projected, (0, 0, 2, 2))
        windows = [padded[:, i : i + language.shape[1]] for i in range(5)]
        return self.score(self.context(torch.cat(windows, dim=-1)))


def batches(items, states):
    # Pad groups of similar lengths. Ignore padding in the loss and metrics.
    order = sorted(items, key=lambda t: len(items[t]) // 6)
    result = []
    for i in range(0, len(order), 256):
        texts = order[i : i + 256]
        width = max(len(items[t]) for t in texts)
        x = np.zeros((len(texts), width, DIM), dtype=np.float32)
        y = np.full((len(texts), width), -1, dtype=np.float32)
        for j, t in enumerate(texts):
            x[j, : len(items[t])] = states[t]
            y[j, : len(items[t])] = items[t]
        if not np.isfinite(x).all():
            raise ValueError("Non-finite training vectors")
        result.append((torch.from_numpy(x), torch.from_numpy(y)))
    print(
        len(items),
        "requests",
        sum(map(len, items.values())),
        "tokens",
        sum(sum(v) for v in items.values()),
        "replacement tokens",
    )
    return result


def main(args):
    torch.manual_seed(3499)
    torch.set_num_threads(args.threads)
    train = examples(False)
    val = {k: v for k, v in examples(True).items() if k not in train}
    states = prepare([*train, *val], args.threads)
    training = batches(train, states)
    validation = batches(val, states)
    del states
    head = RoleCheck()
    print(sum(p.numel() for p in head.parameters()), "copy check parameters")
    opt = torch.optim.AdamW(head.parameters(), lr=0.001)
    loss = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(3.0))
    for epoch in range(6):
        head.train()
        for idx in torch.randperm(len(training)).tolist():
            x, y = training[idx]
            opt.zero_grad()
            valid = y >= 0
            value = loss(head(x).squeeze(-1)[valid], y[valid])
            value.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 1, error_if_nonfinite=True)
            opt.step()
        head.eval()
        fp, missed = 0, 0
        with torch.no_grad():
            for x, y in validation:
                score = head(x).squeeze(-1).sigmoid()
                if not torch.isfinite(score).all():
                    raise ValueError("invalid predictions")
                pred = score >= 0.05
                fp += int((pred & (y == 0)).sum())
                missed += int((~pred & (y == 1)).sum())
        print(epoch + 1, "false positives", fp, "missed", missed)
    model = Policy(contextual=True)
    state = torch.load(WORK / "small-context.pt", map_location="cpu", weights_only=True)
    if state["recipe"]["vocabulary"] != VOCAB:
        raise ValueError("incompatible action vocabulary")
    model.load_state_dict(state["chosen"])
    export(model, args.name, head)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--name", default="small-role")
    args = p.parse_args()
    if (
        not args.name.startswith("small-")
        or not args.name.replace("-", "").isalnum()
        or args.name == "small-context"
    ):
        p.error("Expected a new small model name")
    os.umask(0o077)
    main(args)
