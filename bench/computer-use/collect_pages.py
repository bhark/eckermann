"""Collect physical word edits and verify both the selected token and resulting document."""

import argparse
import base64
import json
import os
import re
import subprocess as sp
from concurrent.futures import ProcessPoolExecutor

from desktop import desktop
from fetch import ROOT
from pages import document, tasks
from reading import decode, lines, read, resolve

DATA = ROOT / "pages"


def record(index):
    folder = DATA / f"{index:05}"
    final = folder / "record.json"
    if final.exists():
        existing = json.loads(final.read_text())
        if index < 240 or existing.get("version") == 2:
            return len(existing["tasks"])
    page = document(index)
    with desktop(dict(page, collect_words=True), sp.DEVNULL) as send:
        frame = send(width=1920)
        image = decode(frame)
        words = read(image)
        accepted = []
        for task in tasks(index):
            word, nth, text = task["word"], task["nth"], task["text"]
            action = dict(op="double", word=word, nth=nth)
            try:
                click, _ = resolve(words, action, image.size)
            except ValueError:
                continue
            result = send(proof=dict(doc=page["doc"], click=click, text=text))
            matches = list(re.finditer(r"\b" + re.escape(word) + r"\b", page["doc"]))
            m = matches[max(0, nth - 1)]
            expected = page["doc"][: m.start()] + (text or word) + page["doc"][m.end() :]
            if result["selection"] != word or result["doc"] != expected:
                continue
            steps = [action]
            if text:
                steps.append(dict(op="type", text=text))
            accepted.append(dict(instruction=task["instruction"], steps=steps))
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "screen.jpg").write_bytes(base64.b64decode(frame["image"]))
    tmp = folder / "record.tmp"
    tmp.write_text(
        json.dumps(dict(version=2, lines=lines(words), tasks=accepted), ensure_ascii=False)
    )
    tmp.replace(final)
    return len(accepted)


def collect(index):
    for _ in range(3):
        try:
            return record(index)
        except (RuntimeError, OSError, sp.SubprocessError) as exc:
            print("retry", index, exc, flush=True)
    raise RuntimeError(f"Failed to collect {index}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages", type=int, default=240)
    p.add_argument("--workers", type=int, default=12)
    args = p.parse_args()
    if not 1 <= args.pages <= 20000:
        p.error("training pages must stay within indices 0 to 19999")
    os.umask(0o077)
    total = 0
    with ProcessPoolExecutor(args.workers) as pool:
        for i, n in enumerate(pool.map(collect, range(args.pages))):
            total += n
            print(i, n, total, flush=True)
