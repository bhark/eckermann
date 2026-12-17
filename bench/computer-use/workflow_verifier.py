"""Independent local language check of a proposed action sequence. Never produces desktop inputs."""

import re
import time

import numpy as np

from fetch import ROOT
from workflow_sources import WORK


def shape(steps):
    return "|".join(
        s.split(" ", 1)[0]
        if s.startswith("@")
        else "="
        if s.startswith("=")
        else "#"
        if s.isdecimal()
        else s
        for s in steps
    )


def effect(signature):
    # Different layouts can require different gestures for the same request.
    # This scores the language only. The controller checks each physical plan.
    keys = signature.split("|")
    if "ctrl+F12" in keys and "ctrl+1" in keys and keys.count("Return") == 2:
        return "split-heading-table"
    return signature


def mask(request, steps):
    """Use consistent placeholders so exchanging the original and new text changes the evidence."""
    values = {}
    for step in steps:
        if step.startswith(("@", "=")):
            start = step[3:] if step.startswith("@") else step[1:]
            if not start or len(values) >= 8:
                raise ValueError("invalid span")
            values[start.casefold()] = (
                "Oslo",
                "Paris",
                "Rome",
                "Berlin",
                "London",
                "Boston",
                "Madrid",
                "Tokyo",
            )[len(values)]
    text = " ".join(request.casefold().split())
    if values:
        regex = (
            r"(?<!\w)(?:"
            + "|".join(re.escape(s) for s in sorted(values, key=len, reverse=True))
            + r")(?!\w)"
        )
        text = re.sub(regex, lambda m: values[m[0]], text)
    return text.rstrip(".?!")


class Encoder:
    def __init__(self, threads=1, *, path=None):
        import onnxruntime as rt
        from tokenizers import Tokenizer

        path = path or ROOT / "models/multilingual"
        self.table = None
        if (path / "encoder.onnx").is_file():
            from workflow_light import Pieces

            self.tok = Pieces(path)
            self.table = np.load(path / "embeddings.npy", allow_pickle=False, mmap_mode="r")
            network = path / "encoder.onnx"
        else:
            self.tok = Tokenizer.from_file(str(path / "tokenizer.json"))
            network = path / "onnx/model_qint8_arm64.onnx"
        opts = rt.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = rt.InferenceSession(str(network), opts, providers=["CPUExecutionProvider"])

    def hidden(self, items):
        encoded = [self.tok.encode(s) for s in items]
        if any(e.overflowing for e in encoded):
            raise ValueError("truncated command")
        ids = [e.ids for e in encoded]
        length = max(map(len, ids))
        if length > 128:
            raise ValueError("command too long for verification")
        inp = np.zeros((len(items), length), dtype=np.int64)
        valid = np.zeros_like(inp)
        for i, row in enumerate(ids):
            inp[i, : len(row)] = row
            valid[i, : len(row)] = 1
        inputs = dict(input_ids=inp, attention_mask=valid, token_type_ids=np.zeros_like(inp))
        if self.table is not None:
            inputs["/embeddings/word_embeddings/Gather_output_0_quantized"] = self.table[inp]
        out = self.session.run(None, inputs)[0]
        return encoded, out, valid

    def __call__(self, items):
        _, out, valid = self.hidden(items)
        vector = (out * valid[:, :, None].astype(np.float32)).sum(1)
        return vector / np.linalg.norm(vector, axis=1, keepdims=True).clip(min=1e-8)


def inference_path():
    root = ROOT / "models/multilingual"
    return root / "mapped" if (root / "mapped/encoder.onnx").is_file() else root


class Verifier:
    def __init__(self, name, encoder=None, *, folder=WORK):
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise ValueError("invalid verifier")
        with np.load(folder / (name + ".npz"), allow_pickle=False) as data:
            self.classes = data["classes"].tolist()
            self.vectors = data["vectors"].astype(np.float32)
            self.labels = data["labels"]
            self.undo = None
            if "undo" in data:
                self.undo = data["undo"].astype(np.float32)
                self.positive = data["positive"]
        self.effects = [effect(name) for name in self.classes]
        self.encoder = encoder or Encoder(path=inference_path())

    def assess(self, request, steps):
        start = time.monotonic()
        result = dict(support=0.0, alternative=0.0)
        if shape(steps) not in self.classes:
            return result
        label = self.classes.index(shape(steps))
        try:
            v = self.encoder([mask(request, steps)])[0]
        except ValueError:
            return result
        # A single query should not fan out into a threaded BLAS worker pool.
        votes = {}
        if steps == ["ctrl+z"] and self.undo is not None:
            # check() has already rejected stale references. Compare only
            # against situations where a prior insertion is available.
            scores = np.einsum("ij,j->i", self.undo, v)
            same = self.positive
            # One close match can obscure a negation or a reference to an
            # earlier insertion. Also require a majority among the nearest eight.
            nearest = np.argpartition(-scores, 7)[:8]
            votes["undo_votes"] = int(same[nearest].sum())
        else:
            scores = np.einsum("ij,j->i", self.vectors, v)
            same = np.asarray([e == self.effects[label] for e in self.effects])[self.labels]
        return dict(
            **votes,
            support=round(float(scores[same].max()), 5),
            alternative=round(float(scores[~same].max()), 5),
            verifier_ms=round((time.monotonic() - start) * 1000),
        )


class Review:
    """Veto poorly supported edits. Never replace a proposed plan with the closest example."""

    def __init__(self, minimum, name="support", encoder=None, *, folder=WORK):
        if not 0 < minimum <= 1:
            raise ValueError("invalid support threshold")
        self.minimum = minimum
        self.verifier = Verifier(name, encoder, folder=folder)

    def __call__(self, request, steps, row):
        detail = self.verifier.assess(request, steps)
        row.update(detail)
        if (
            detail["support"] < self.minimum
            or detail["support"] <= detail["alternative"]
            or detail.get("undo_votes", 8) <= 4
        ):
            return "uncertain instruction, try rephrasing the whole request"
        return None
