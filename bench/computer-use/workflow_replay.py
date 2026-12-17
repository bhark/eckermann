"""Measure next-action prediction on unseen human demonstrations without replaying inputs."""

import argparse
import base64
import json
import math
import os
import subprocess as sp
import time
from collections import Counter
from pathlib import Path

from agent import plan, server, validate
from policy import prompt
from report import times
from workflow_video import records


def examples(part, source=None):
    seen = {}
    for folder, item in records():
        if item["partition"] != part or source and item["source"] != source:
            continue
        history = []
        for step in item["steps"]:
            image = folder / f"{step['index']}.jpg"
            key = (item["source"], item["app"], item["id"], step["index"])
            if key in seen:
                raise ValueError(f"duplicate recording {key}")
            seen[key] = True
            state = dict(instruction=item["instruction"], last_dictation="", actions=history[-8:])
            yield key, image, state, step["action"]
            history.append(step["action"])


def human_rows():
    for _, path, state, a in examples("train"):
        yield (
            path,
            prompt(state["instruction"], "", state["actions"]),
            json.dumps(a, ensure_ascii=False, separators=(",", ":")),
        )


def compare(target, prediction):
    """Report exact nonspatial actions and screen-relative error on pointing actions."""
    if target["op"] != prediction.get("op"):
        return dict(match=False, kind=False)
    if "x" not in target:
        return dict(match=validate(target) == validate(prediction), kind=True)
    dist = 0
    for suffix in ["", "2"] if target["op"] == "drag" else [""]:
        dist = max(
            dist,
            math.hypot(*(target[axis + suffix] - prediction[axis + suffix] for axis in ("x", "y"))),
        )
    return dict(match=dist <= 30, kind=True, distance=round(dist, 2))


def score(post, model, source, limit):
    for i, (key, path, state, target) in enumerate(examples("validation", source)):
        if limit and i >= limit:
            break
        frame = dict(image=base64.b64encode(path.read_bytes()).decode())
        row = dict(model=model, key=key, op=target["op"])
        start = time.monotonic()
        try:
            prediction = plan(post, state, [frame], "solo")[0]
            row.update(compare(target, prediction))
        except (ValueError, TypeError, KeyError, IndexError, OSError, RuntimeError) as err:
            row.update(match=False, kind=False, error=type(err).__name__)
        row["ms"] = round(1000 * (time.monotonic() - start))
        print(json.dumps(row), flush=True)


def summarize(paths):
    rows = [json.loads(line) for path in paths for line in path.read_text().splitlines()]
    counts = Counter((r["model"], tuple(r["key"])) for r in rows)
    if not counts or max(counts.values()) != 1:
        raise ValueError("Missing or repeated predictions")
    for model in sorted({r["model"] for r in rows}):
        for source in sorted({r["key"][0] for r in rows}):
            group = [r for r in rows if r["model"] == model and r["key"][0] == source]
            if not group:
                continue
            clicks = [r for r in group if r["op"] in {"click", "double", "right", "drag"}]
            print(
                model,
                source,
                "all",
                len(group),
                "match",
                sum(r["match"] for r in group),
                "kind",
                sum(r["kind"] for r in group),
                "point",
                sum(r["match"] for r in clicks),
                len(clicks),
                "errors",
                sum("error" in r for r in group),
                "ms",
                times(r["ms"] for r in group),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="policy-intent-1")
    p.add_argument("--source", choices=["VideoCUA", "AgentNet"])
    p.add_argument("--limit", type=int)
    p.add_argument("--device", default="CUDA0")
    p.add_argument("--summary", nargs="+", type=Path)
    args = p.parse_args()
    os.umask(0o077)
    if args.summary:
        summarize(args.summary)
    else:
        with server(args.model, args.device, sp.DEVNULL) as (post, _, _):
            score(post, args.model, args.source, args.limit)
