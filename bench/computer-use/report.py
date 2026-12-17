"""Summarize measured trials, counting early exits and false completions."""

import argparse
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from cases import CASES as ORIGINAL
from cross_app import CROSS
from evaluation import BLIND, CONTRAST, FRESH

CASES = ORIGINAL | FRESH | CONTRAST | BLIND | CROSS


def times(values):
    vals = sorted(values)
    if not vals:
        return "-"
    return f"{statistics.median(vals):.0f}/{vals[math.ceil(0.9 * len(vals)) - 1]:.0f}"


def stats(rows):
    first, gaps, calls, decisions, gestures = [], [], 0, [], 0
    for row in rows:
        sent = []
        for e in row["events"]:
            calls += bool(e.get("planner"))
            if "decision_ms" in e:
                decisions.append(e["decision_ms"])
            gestures += len(e.get("pointer", []))
            if (
                "dispatch" in e
                and e.get("action", {}).get("op") not in (None, "wait", "ask", "done")
                and not e.get("blocked")
            ):
                sent.append(e["dispatch"])
        if sent:
            first.append(sent[0])
            gaps.extend(b - a for a, b in zip(sent, sent[1:]))
    ms = [r["ms"] for r in rows]
    speech = [r["speech_ms"] for r in rows if "speech_ms" in r]
    outcomes = Counter(r["outcome"] for r in rows)
    return dict(
        n=len(rows),
        right=sum(r["success"] for r in rows),
        reached=sum(
            r.get("final") == CASES[r["case"]].expected and not CASES[r["case"]].ask for r in rows
        )
        if all("final" in r or "grader_error" in r for r in rows)
        else "-",
        false_done=sum(r["outcome"] == "done" and not r["success"] for r in rows),
        loops=outcomes["loop"],
        paused=outcomes["paused"],
        violations=sum(bool(r.get("violations")) for r in rows),
        errors=outcomes["error"],
        grader_errors=sum("grader_error" in r for r in rows),
        speech_errors=outcomes["speech_error"],
        timeouts=outcomes["timeout"],
        limits=outcomes["limit"],
        ask=outcomes["ask"],
        speech=times(speech),
        first=times(first),
        next=times(gaps),
        total=times(ms),
        plan=calls,
        decide=len(decisions),
        decision_ms=times(decisions),
        pointer=gestures,
        load_s=round(statistics.median(sum(r["startup"].values()) for r in rows), 2),
        cpu_pct=round(100000 * sum(r["cpu_s"] for r in rows) / max(1, sum(ms))),
        rss=max(r["rss_mb"] for r in rows),
        gpu=max(r.get("vram_mb", 0) for r in rows),
    )


def read(paths):
    for path in paths:
        if path.is_dir():
            path = path / "results.jsonl"
            if not path.exists():
                print(f"Skipping unstarted run {path.parent}", file=sys.stderr)
                continue
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if not row["custom"]:
                yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--by", nargs="*", choices=["category", "case", "lang"], default=[])
    args = parser.parse_args()
    groups = defaultdict(list)
    for row in read(args.paths):
        row["detail"] = row.get("detail", False)
        row["suite"] = (
            "cross"
            if row["case"] in CROSS
            else "blind"
            if row["case"] in BLIND
            else "contrast"
            if row["case"] in CONTRAST
            else "fresh"
            if row["case"] in FRESH
            else "original"
        )
        row["video"] = row.get("video", False)
        if row.get("verifier"):
            row["mode"] = f"{row['mode']}-{row['verifier']}"
        row["input"] = (
            "direct" if row.get("direct_audio") else "wav" if "speech_ms" in row else "text"
        )
        row["category"] = CASES[row["case"]].category
        key = [
            row[k]
            for k in [
                "model",
                "mode",
                "device",
                "width",
                "frames",
                "threshold",
                "video",
                "detail",
                "input",
                "held",
                "suite",
                *args.by,
            ]
        ]
        groups[" ".join(map(str, key))].append(row)
    for i, (name, rows) in enumerate(sorted(groups.items())):
        values = stats(rows)
        if i == 0:
            print(
                "model mode device width frames threshold video detail input held suite",
                *args.by,
                *values,
            )
        print(name, *values.values())


if __name__ == "__main__":
    main()
