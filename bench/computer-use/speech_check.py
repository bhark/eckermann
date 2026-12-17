"""Measure Danish read speech and command transcripts without dispatching input."""

import argparse
import hashlib
import json
import re
import subprocess as sp
import tarfile
import time
from pathlib import Path

from evaluation import CONTRAST
from fetch import ROOT
from report import times

PROMPT = "Markér ordet, erstat den sidste tekst, fortryd, fjern eller tilføj et punktum."
REFERENCE_SHA = "84f731c8393f1ea0bcabee26ba6a9a797ec331b8ab4144054a2722955df803b6"


def norm(text):
    return re.findall(r"\w+", text.casefold())


def edits(a, b):
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a):
        row = [i + 1]
        for j, y in enumerate(b):
            row.append(min(row[-1] + 1, previous[j + 1] + 1, previous[j] + (x != y)))
        previous = row
    return previous[-1]


def natural(count):
    refs = (ROOT / "da-test.tsv").read_bytes()
    if hashlib.sha256(refs).hexdigest() != REFERENCE_SHA:
        raise ValueError("Unexpected FLEURS references")
    dest = ROOT / "natural-da"
    dest.mkdir(exist_ok=True)
    records = [line.split("\t") for line in refs.decode().splitlines()[:count]]
    missing = {f"test/{row[1]}": dest / row[1] for row in records if not (dest / row[1]).exists()}
    if missing:
        with tarfile.open(ROOT.parent / "live-dictation/fleurs-da-test.tar.gz", "r|gz") as archive:
            for info in archive:
                if info.name in missing and info.isfile():
                    tmp = missing.pop(info.name)
                    tmp.write_bytes(archive.extractfile(info).read())
                    if not missing:
                        break
    for row in records:
        yield row[1], dest / row[1], row[2], PROMPT


def commands(folder):
    for name, case in CONTRAST.items():
        yield name, folder / (name + "-da.wav"), case.da, PROMPT + " " + case.spec["recent"].strip()


def listen(proc, wav, context=""):
    event, ms = listen_scored(proc, wav, context)
    return event["text"], ms


def minimum_score(event):
    scores = event.get("scores")
    if (
        not isinstance(scores, list)
        or not scores
        or not all(type(v) in (float, int) and 0 <= v <= 1 for v in scores)
    ):
        return 0.0
    return min(scores)


def listen_scored(proc, wav, context=""):
    if any(c in str(wav) + context for c in "\t\n\r"):
        raise ValueError("Invalid input to speech stream")
    start = time.monotonic()
    print(f"wav\t{wav}\t{context}", file=proc.stdin, flush=True)
    response = json.loads(proc.stdout.readline())
    if response["kind"] != "command":
        raise RuntimeError(response)
    return response, round((time.monotonic() - start) * 1000)


def compare(items):
    models = ROOT / "models"
    cmd = [
        ROOT / "target/release/examples/command_audio",
        "da",
        models / "ggml-edda-v0.2-q8_0.bin",
        models / "ggml-silero-v6.2.0.bin",
        "--stream",
    ]
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, text=True) as proc:
        try:
            if json.loads(proc.stdout.readline())["kind"] != "ready":
                raise RuntimeError("speech helper unavailable")
            for key, wav, reference, context in items:
                first, ms = listen(proc, wav)
                second, extra = listen(proc, wav, context)
                a, b, c = map(norm, (first, second, reference))
                yield dict(
                    case=key,
                    words=len(c),
                    plain=edits(a, c),
                    prompted=edits(b, c),
                    disagree=a != b,
                    ms=ms,
                    extra=extra,
                )
        finally:
            proc.terminate()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, default=40)
    p.add_argument("--commands", type=Path)
    p.add_argument(
        "--script", action="store_true", help="Print Danish recording filenames and prompts"
    )
    args = p.parse_args()
    if args.script:
        for _, path, text, _ in commands(Path(".")):
            print(path.name, text, sep="\t")
        raise SystemExit
    items = list(commands(args.commands) if args.commands else natural(args.count))
    rows = list(compare(items))
    stats = {k: sum(r[k] for r in rows) for k in ("plain", "prompted", "words", "disagree")}
    print(
        json.dumps(
            dict(
                **stats,
                n=len(rows),
                first_ms=times(r["ms"] for r in rows),
                second_ms=times(r["extra"] for r in rows),
            )
        )
    )
