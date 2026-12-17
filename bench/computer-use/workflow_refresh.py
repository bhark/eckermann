"""Re-read recorded screens with production preprocessing. Never revisit the grader state."""

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

from PIL import Image

from workflow_policy import transcript
from workflow_read import PageReader
from workflow_sources import WORK


@lru_cache(maxsize=1)
def reader():
    return PageReader()


def refresh(task):
    name, index = task
    folder = WORK / name / f"{index:05}"
    record = folder / "record.json"
    target = folder / "reading.json"
    for _ in range(120):
        if record.exists():
            break
        time.sleep(5)
    if not record.exists():
        raise FileNotFoundError(record)
    src = folder / "screen.jpg"
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    if not target.exists() or json.loads(target.read_text())["sha256"] != digest:
        with Image.open(src) as image:
            words = reader()(image)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(dict(sha256=digest, screen=transcript(words)), ensure_ascii=False)
        )
        tmp.replace(target)
    return task


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--recent", type=int, required=True)
    p.add_argument("--rich", type=int, required=True)
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    os.umask(0o077)
    tasks = [
        (name, i)
        for i in range(max(args.pages, args.recent, args.rich))
        for name, n in (("edits", args.pages), ("recent", args.recent), ("writer", args.rich))
        if i < n
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        for i, k in enumerate(pool.map(refresh, tasks)):
            if (i + 1) % 100 == 0 or i + 1 == len(tasks):
                print(i + 1, k, flush=True)
