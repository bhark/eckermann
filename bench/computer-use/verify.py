"""Learn whether the last visual transition satisfied the request."""

import argparse
import json
import random

import numpy as np
from PIL import Image, ImageChops

from fetch import ROOT

LABELS = ("complete", "progress", "unchanged", "incorrect", "uncertain")
BASE = ROOT / "models/verifier"


def crop(before, after):
    delta = ImageChops.difference(before, after).convert("L").point(lambda x: 255 if x > 45 else 0)
    rect = delta.getbbox()
    x, y, r, b = rect or (0, 0, before.width, before.height)
    side = max(224, r - x + 24, b - y + 24)
    x = max(0, min(before.width - side, (x + r - side) // 2))
    y = max(0, min(before.height - side, (y + b - side) // 2))
    return np.stack(
        [
            np.asarray(im.crop((x, y, x + side, y + side)).resize((224, 224))).transpose(2, 0, 1)
            for im in (before, after)
        ]
    )


def describe(instruction, recent, action):
    return (
        instruction + " | " + recent + " | " + action.get("key", action.get("text", action["op"]))
    )


def pairs(item):
    """Mix real edits with no-op controls, missing context and counterfactual requests."""
    actions = item["actions"]
    n = len(actions)
    cmd, txt = item["instruction"], item["recent"]
    for i, act in enumerate(actions):
        yield i, i + 1, describe(cmd, txt, act), 0 if i + 1 == n else 1
    yield n, n + 1, describe(cmd, txt, item["negative"]), 3
    yield 0, n, describe(cmd, txt, actions[-1]), 0
    yield 0, 0, describe(cmd, txt, actions[0]), 2
    yield n, n, describe(cmd, txt, dict(op="wait")), 2
    yield n + 1, n + 1, describe(cmd, txt, dict(op="wait")), 2
    ambiguous = "Ret det." if item["index"] % 2 else "Fix it."
    yield 0, n, describe(ambiguous, "", actions[-1]), 4
    yield 0, n + 1, describe(ambiguous, "", item["negative"]), 4
    yield 0, n, describe("Clear all text.", "", actions[-1]), 3
    yield 0, n + 1, describe(cmd, txt, item["negative"]), 3


def matched_pairs(item, siblings):
    """Reuse real steps as mistakes under a competing request on the same document."""
    actions = item["actions"]
    for i, action in enumerate(actions):
        desc = describe(item["instruction"], item["recent"], action)
        if item.get("mistake"):
            yield i, i, "Proposal | " + desc, 3
            yield i, i + 1, desc, 3
            continue
        # An identical pair with the proposal prefix contains no future pixels.
        yield i, i, "Proposal | " + desc, 1
        yield i, i + 1, desc, 0 if i + 1 == len(actions) else 1
        if i:
            continue
        for other in siblings:
            if other["setup"] != item["setup"] or other["actions"][:1] == [action]:
                continue
            wrong = describe(other["instruction"], other["recent"], action)
            yield i, i, "Proposal | " + wrong, 3
            yield i, i + 1, wrong, 3


def features(model, tokenizer, examples, matched=False):
    import torch

    images = []
    lookup = {}
    texts = []
    indices = []
    labels = []
    for folder, item in examples:
        transitions = matched_pairs(item, [row for _, row in examples]) if matched else pairs(item)
        frames = [
            Image.open(folder / f"{i}.jpg").convert("RGB")
            for i in range(len(item["actions"]) + (1 if matched else 2))
        ]
        for a, b, text, label in transitions:
            key = (folder, a, b)
            if key not in lookup:
                lookup[key] = len(images)
                images.append(crop(frames[a], frames[b]))
            indices.append(lookup[key])
            texts.append(text)
            labels.append(label)
    pixels = torch.from_numpy(np.concatenate(images)).to("cuda", dtype=torch.bfloat16) / 127.5 - 1.0
    encoded = torch.cat(
        [model.vision_model(pixel_values=x).pooler_output for x in pixels.split(128)]
    )
    ab = encoded.reshape(len(images), 2, -1)[indices]
    tokens = tokenizer(
        texts, max_length=64, truncation=True, padding="max_length", return_tensors="pt"
    )
    t = torch.cat(
        [
            model.text_model(input_ids=chunk).pooler_output
            for chunk in tokens.input_ids.cuda().split(128)
        ]
    )
    return combine(ab[:, 0].float(), ab[:, 1].float(), t.float()), torch.tensor(
        labels, device="cuda"
    )


def combine(before, after, text):
    import torch

    return torch.cat([before, after, after - before, text], dim=1)


def train(count):
    import torch
    from torch import nn
    from transformers import AutoTokenizer, SiglipModel

    from train import records

    torch.manual_seed(42)
    model = SiglipModel.from_pretrained(BASE, dtype=torch.bfloat16).eval().cuda()
    tok = AutoTokenizer.from_pretrained(BASE)
    matched = count in ("matched", "mined")
    if matched:
        from intentions import TOTAL, TRAIN
        from intentions import records as recordings

        subsets = (list(recordings(TRAIN, TOTAL)), list(recordings()))
        if count == "mined":
            failures = [
                (p.parent, json.loads(p.read_text()))
                for p in sorted((ROOT / "mistakes").glob("*/record.json"))
            ]
            if not failures:
                raise ValueError("Collect controller mistakes first")
            subsets[1].extend(failures)
    else:
        items = list(records(count))
        random.Random(42).shuffle(items)
        subsets = (items[: len(items) // 10], items[len(items) // 10 :])
    sets = []
    for subset in subsets:
        with torch.no_grad():
            chunks = []
            for j in range(0, len(subset), 16):
                chunk = subset[j : j + 16]
                encoded = features(model, tok, chunk, matched)
                # Oversample observed damage relative to simulated mismatches.
                chunks.extend([encoded] * (12 if chunk[0][1].get("mistake") else 1))
                if j % 320 == 0:
                    print("encoded", j, len(subset), flush=True)
            sets.append(tuple(torch.cat(x) for x in zip(*chunks)))
    (vx, vy), (x, y) = sets
    head = nn.Sequential(
        nn.LayerNorm(x.shape[1]),
        nn.Linear(x.shape[1], 256),
        nn.GELU(),
        nn.Dropout(0.1),
        nn.Linear(256, len(LABELS)),
    ).cuda()
    opt = torch.optim.AdamW(head.parameters(), lr=0.001)
    for epoch in range(10):
        head.train()
        for idx in torch.randperm(len(x), device="cuda").split(128):
            opt.zero_grad()
            loss = nn.functional.cross_entropy(head(x[idx]), y[idx])
            loss.backward()
            opt.step()
        head.eval()
        with torch.no_grad():
            pred = head(vx).argmax(1)
            confusion = torch.bincount(vy * 5 + pred, minlength=25).view(5, 5)
            print(
                epoch,
                "accuracy",
                float((pred == vy).float().mean()),
                confusion.tolist(),
                flush=True,
            )
    folder = ROOT / f"verifier-{count}"
    folder.mkdir(exist_ok=True)
    torch.save(head.state_dict(), folder / "head.pt")
    (folder / "scores.json").write_text(
        json.dumps(
            dict(labels=LABELS, train=len(y), validation=len(vy), confusion=confusion.tolist())
        )
    )
    torch.onnx.export(
        head.cpu(),
        (x[:1].cpu(),),
        folder / "head.onnx",
        input_names=["features"],
        output_names=["logits"],
        dynamo=False,
        opset_version=18,
    )
    from onnxruntime.quantization import QuantType, quantize_dynamic

    quantize_dynamic(folder / "head.onnx", folder / "head-int8.onnx", weight_type=QuantType.QInt8)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, default=1000)
    variants = p.add_mutually_exclusive_group()
    variants.add_argument("--matched", action="store_true")
    variants.add_argument("--mined", action="store_true")
    args = p.parse_args()
    train("mined" if args.mined else "matched" if args.matched else args.count)


class Runtime:
    def __init__(self, count):
        import onnxruntime as rt
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(BASE / "tokenizer.json"))
        self.tok.enable_padding(length=64, pad_id=0, pad_token="<pad>")
        self.tok.enable_truncation(max_length=64)
        options = rt.SessionOptions()
        options.intra_op_num_threads = 3

        def session(path):
            return rt.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

        self.encoders = session(ROOT / "encoders-int8.onnx")
        self.head = session(ROOT / f"verifier-{count}/head-int8.onnx")

    def __call__(self, before, after, command, recent, action, proposal=False):
        import base64
        import io

        def decode(frame):
            return Image.open(io.BytesIO(base64.b64decode(frame["image"]))).convert("RGB")

        pixels = crop(decode(before), decode(after)).astype(np.float32) / 127.5 - 1
        text = describe(command, recent, action)
        ids = self.tok.encode(("Proposal | " if proposal else "") + text).ids
        (x,) = self.encoders.run(None, dict(pixels=pixels, tokens=np.array([ids], dtype=np.int64)))
        (pred,) = self.head.run(None, dict(features=x))
        probs = np.exp(pred - pred.max())
        return LABELS[pred.argmax()], float(probs.max() / probs.sum())
