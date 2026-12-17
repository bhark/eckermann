"""Keep the multilingual vocabulary and quantized input table on disk between requests."""

import argparse
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from fetch import MODELS, ROOT, digest

ASSETS = ("encoder.onnx", "embeddings.npy", "pieces.db", "normalizer.json")


def convert(source, dest):
    """Split the pinned Gather from the graph without changing any weights."""
    import onnx
    from onnx import helper, numpy_helper

    for filename, sha in MODELS["multilingual"]["files"].items():
        if digest(source / filename, sha) != sha:
            raise ValueError(f"Incorrect multilingual asset {filename}")
    model = onnx.load(source / "onnx/model_qint8_arm64.onnx")
    graph = model.graph
    table = next(
        v for v in graph.initializer if v.name == "embeddings.word_embeddings.weight_quantized"
    )
    uses = [node for node in graph.node if table.name in node.input]
    if (
        len(uses) != 1
        or uses[0].op_type != "Gather"
        or list(uses[0].input) != [table.name, "input_ids"]
        or list(table.dims) != [250037, 384]
        or table.data_type != onnx.TensorProto.UINT8
    ):
        raise ValueError("Unexpected input embedding layout")
    gather = uses[0]
    np.save(dest / "embeddings.npy", numpy_helper.to_array(table), allow_pickle=False)
    graph.input.append(
        helper.make_tensor_value_info(
            gather.output[0], table.data_type, ["batch_size", "sequence_length", 384]
        )
    )
    graph.node.remove(gather)
    graph.initializer.remove(table)
    onnx.checker.check_model(model)
    onnx.save(model, dest / "encoder.onnx")

    raw = json.loads((source / "tokenizer.json").read_text())
    model = raw["model"]
    if model["type"] != "Unigram" or model["unk_id"] != 3:
        raise ValueError("Unexpected vocabulary")
    vocab = model.pop("vocab")
    with closing(sqlite3.connect(dest / "pieces.db")) as db:
        db.execute(
            "CREATE TABLE pieces (piece TEXT PRIMARY KEY, idx INTEGER, score REAL) WITHOUT ROWID"
        )
        with db:
            db.executemany(
                "INSERT INTO pieces VALUES (?,?,?)", ((w, i, s) for i, (w, s) in enumerate(vocab))
            )
    # Keep the original minimum score, which sets the penalty for unseen characters.
    minimum = min(range(len(vocab)), key=lambda i: vocab[i][1])
    raw["added_tokens"] = []
    model["vocab"] = vocab[:4]
    config = dict(
        tokenizer=raw, minimum=[minimum, *vocab[minimum]], longest=max(len(w) for w, _ in vocab)
    )
    (dest / "normalizer.json").write_text(json.dumps(config))


class Pieces:
    """Let the original unigram decoder choose among every possible substring of the input."""

    def __init__(self, path):
        from tokenizers import Tokenizer

        config = json.loads((path / "normalizer.json").read_text())
        self.base = Tokenizer.from_str(json.dumps(config["tokenizer"]))
        self.start = config["tokenizer"]["model"]["vocab"]
        self.limit = config["longest"]
        self.minimum = config["minimum"]
        self.path = (path / "pieces.db").resolve().as_uri() + "?mode=ro&immutable=1"

    def encode(self, text):
        from tokenizers import models

        if len(text) > 1200 or any(s in text for s in ("<s>", "</s>", "<pad>", "<unk>", "<mask>")):
            raise ValueError("unsupported command")
        norm = self.base.normalizer.normalize_str(text)
        parts = self.base.pre_tokenizer.pre_tokenize_str(norm)
        candidates = sorted(
            {
                w[i:j]
                for w, _ in parts
                for i in range(len(w))
                for j in range(i + 1, min(len(w), i + self.limit) + 1)
            }
        )
        idx, word, score = self.minimum
        lookup = {idx: (word, score)}
        with closing(sqlite3.connect(self.path, uri=True)) as db:
            for i in range(0, len(candidates), 512):
                group = candidates[i : i + 512]
                query = (
                    "SELECT idx,piece,score FROM pieces WHERE piece IN ("
                    + ",".join("?" for _ in group)
                    + ")"
                )
                for j, w, s in db.execute(query, group):
                    if j >= 4:
                        lookup[j] = (w, s)
        order = sorted(lookup)
        original = [0, 1, 2, 3, *order]
        self.base.model = models.Unigram(
            [*(tuple(entry) for entry in self.start), *(lookup[i] for i in order)], unk_id=3
        )
        encoded = self.base.encode(text)
        return SimpleNamespace(
            ids=[original[i] for i in encoded.ids],
            offsets=encoded.offsets,
            overflowing=encoded.overflowing,
        )


def build():
    source = ROOT / "models/multilingual"
    dest = source / "mapped"
    with tempfile.TemporaryDirectory(dir=source) as folder:
        tmp = Path(folder)
        convert(source, tmp)
        dest.mkdir(exist_ok=True)
        for f in reversed(ASSETS):
            (tmp / f).replace(dest / f)
            print(f, (dest / f).stat().st_size)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    os.umask(0o077)
    build()
