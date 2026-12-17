"""Verify editor actions and labels against real clipboard selections and document contents."""

import argparse
import base64
import hashlib
import json
import os
import subprocess as sp
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

from desktop import desktop
from reading import Reader, decode
from workflow_examples import page, training_tasks
from workflow_policy import basic, locate, transcript
from workflow_sources import WORK

DATA = WORK / "edits"


@lru_cache(maxsize=1)
def reader():
    return Reader()


def actions(steps, words, size):
    for step in steps:
        if step.startswith("@"):
            yield locate(step, words, size)[0]
        elif step not in ("?", "."):
            yield basic(step)


def record(index):
    folder = DATA / f"{index:05d}"
    path = folder / "record.json"
    if path.exists() and json.loads(path.read_text()).get("version") == 2:
        return Counter(i["group"] for i in json.loads(path.read_text())["tasks"])
    spec = page(index)
    accepted = []
    with desktop(spec, sp.DEVNULL) as send:
        frame = send(width=1920)
        image = decode(frame)
        words = reader()(image)
        for t in training_tasks(spec, index):
            try:
                moves = list(actions(t["steps"], words, image.size))
            except ValueError:
                continue
            if moves:
                result = send(example_trace=dict(doc=spec["doc"], actions=moves))
                if result != {"selection": t["selection"], "doc": t["expected"]}:
                    continue
            accepted.append(
                dict(
                    request=t["request"],
                    group=t["group"],
                    steps=t["steps"],
                    result=hashlib.sha256(
                        (t["expected"] + "\0" + t["selection"]).encode()
                    ).hexdigest(),
                )
            )
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "screen.jpg").write_bytes(base64.b64decode(frame["image"]))
    temp = folder / "record.tmp"
    temp.write_text(
        json.dumps(
            dict(
                index=index,
                version=2,
                source=spec["source"],
                screen=transcript(words),
                tasks=accepted,
            ),
            ensure_ascii=False,
        )
    )
    temp.replace(path)
    return Counter(i["group"] for i in accepted)


def collect(index):
    for i in range(3):
        try:
            return record(index)
        except (RuntimeError, OSError, sp.SubprocessError) as err:
            print("retry", i, index, str(err)[:80], flush=True)
    raise RuntimeError(f"failed to collect page {index}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--start", type=int, default=0)
    args = p.parse_args()
    os.umask(0o077)
    counts = Counter()
    with ProcessPoolExecutor(args.workers) as pool:
        for i, c in enumerate(pool.map(collect, range(args.start, args.start + args.pages))):
            counts.update(c)
            if i < 5 or i % 20 == 0 or i + 1 == args.pages:
                print(i + 1, counts.total(), dict(counts), flush=True)
