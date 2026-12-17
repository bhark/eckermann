"""Optionally add contextual request embeddings. Cache only generated training commands."""

import argparse
import hashlib
import os
import sqlite3
import time
from contextlib import closing

import numpy as np

from workflow_small import TOKENS
from workflow_sources import WORK
from workflow_verifier import Encoder

DIM = 384


def aligned(encoder, items):
    """Average subword states overlapping each word of the original request."""
    encoded, out, _ = encoder.hidden(items)
    for text, e, vector in zip(items, encoded, out):
        offsets = np.asarray(e.offsets)
        ranges = np.array([m.span() for m in TOKENS.finditer(text)])
        overlap = (ranges[:, 0, None] < offsets[:, 1]) & (ranges[:, 1, None] > offsets[:, 0])
        weights = overlap.astype(np.float32)
        weights /= weights.sum(1, keepdims=True).clip(min=1)
        yield np.einsum("ij,jk->ik", weights, vector[: len(offsets)])


def identity(text):
    return hashlib.sha256(text.encode()).digest()


def prepare(requests, threads=3, batch=32):
    """Return one dense matrix per unique training request, never read at inference time."""
    start = time.monotonic()
    wanted = {identity(t): t for t in requests}
    result = {}
    with closing(sqlite3.connect(WORK / "multilingual-v1.sqlite3")) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS embeddings (key BLOB PRIMARY KEY, vec BLOB NOT NULL)"
        )
        for key, raw in db.execute("SELECT key,vec FROM embeddings"):
            if key in wanted:
                result[wanted.pop(key)] = np.frombuffer(raw, dtype=np.float16).reshape(-1, DIM)
        todo = sorted(wanted.values(), key=len)
        print("cached", len(result), "to encode", len(todo), flush=True)
        if todo:
            encoder = Encoder(threads)
            for i in range(0, len(todo), batch):
                chunk = todo[i : i + batch]
                states = list(aligned(encoder, chunk))
                with db:
                    for text, state in zip(chunk, states):
                        value = state.astype(np.float16)
                        result[text] = value
                        db.execute(
                            "INSERT OR IGNORE INTO embeddings VALUES (?,?)",
                            (identity(text), value.tobytes()),
                        )
                if i % (batch * 100) == 0:
                    print("encoded", i, round(time.monotonic() - start, 1), flush=True)
    return result


if __name__ == "__main__":
    from workflow_contrasts import contrasted
    from workflow_data import records

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--seed", type=int, default=237)
    p.add_argument("--pages", type=int, default=2100)
    p.add_argument("--recent", type=int, default=1200)
    p.add_argument("--rich", type=int, default=1200)
    p.add_argument("--dictated", type=int, default=0)
    p.add_argument("--paraphrases", action="store_true")
    p.add_argument("--sections", type=int, default=0)
    a = p.parse_args()
    os.umask(0o077)
    data = records(
        a.pages,
        a.recent,
        a.rich,
        refreshed=True,
        augment=True,
        dictated=a.dictated,
        sections=a.sections,
        paraphrases=a.paraphrases,
    )
    print("prepared", len(prepare((r["request"] for _, r in contrasted(data, a.seed)), a.threads)))
