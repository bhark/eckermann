"""Audit complete, traced desktop runs. No controller code imports this module."""

import argparse
import json
import subprocess
import time
from pathlib import Path

from cross_app import CROSS
from evaluation import violations


def audit(rows):
    indexed = {}
    configs = set()
    for row in rows:
        key, lang = row["case"], row["lang"]
        case = CROSS.get(key)
        if (
            not case
            or row["custom"]
            or lang not in ("en", "da")
            or (key, lang) in indexed
        ):
            raise ValueError(f"Unexpected or duplicate trial: {key}-{lang}")
        if (
            row.get("instruction") != getattr(case, lang)
            or "speech_ms" in row
            or row.get("direct_audio")
        ):
            raise ValueError(
                "Expected a traced text run with the original instructions"
            )
        configs.add(
            tuple(
                row[name]
                for name in (
                    "model",
                    "mode",
                    "device",
                    "width",
                    "frames",
                    "video",
                    "detail",
                )
            )
        )
        issues = violations(row["events"], case)
        success = case.score(row.get("final"), row["outcome"]) and not issues
        if row["success"] != success or issues != row.get("violations", []):
            raise ValueError(
                f"Score disagrees with final state or action log: {key}-{lang}"
            )
        indexed[key, lang] = row
    if len(indexed) != len(CROSS) * 2 or len(configs) != 1:
        raise ValueError("Expected one configuration and every task in both languages")
    return indexed


def recheck(row):
    """Replay only issued physical inputs in a new guest. Never turn a failure into a pass."""
    from agent import validate
    from desktop import desktop

    case = CROSS[row["case"]]
    try:
        with desktop(case.spec, subprocess.DEVNULL) as send:
            start = time.monotonic()
            for event in row["events"]:
                if "dispatch" not in event or event.get("blocked"):
                    continue
                action = event["action"]
                if action["op"] in ("ask", "done"):
                    continue
                time.sleep(
                    max(
                        0,
                        min(180, event["dispatch"] / 1000) - (time.monotonic() - start),
                    )
                )
                send(action=validate(action))
            time.sleep(max(0, min(180, row["ms"] / 1000) - (time.monotonic() - start)))
            actual = send(observe=case.spec["app"])
        ok = case.score(actual, row["outcome"])
        return {"confirmed": ok, "final": actual}
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as err:
        return {"confirmed": False, "error": str(err)}


def review(path, *, replay=False):
    runs = audit(
        [json.loads(s) for s in (path / "results.jsonl").read_text().splitlines()]
    )
    first = next(iter(runs.values()))
    trials = []
    for key in CROSS:
        for lang in ("en", "da"):
            row = runs[key, lang]
            events = []
            check = None
            if row["success"] and replay:
                check = recheck(row)
                print(key, lang, check, flush=True)
            folder = path.name + "/" + key + "-" + lang + "/"
            for i, event in enumerate(row["events"]):
                action = event.get("action")
                status = (
                    "blocked"
                    if event.get("blocked")
                    else "issued"
                    if "dispatch" in event
                    else "no input"
                )
                if event.get("stale"):
                    status = "screen changed"
                elif "completion_check" in event:
                    status = "visual check · " + event["completion_check"]
                events.append([folder + f"{i:02}.jpg", event["at"], status, action])
            if (path / (key + "-" + lang) / "final.jpg").is_file():
                events.append([folder + "final.jpg", row["ms"], "end", None])
            trials.append(
                {
                    "passed": row["success"] and (check is None or check["confirmed"]),
                    "replay": check,
                    "stop": row["outcome"],
                    "ms": row["ms"],
                    "final": row.get("final"),
                    "issues": row.get("violations", []),
                    "checks": [
                        e["completion_check"]
                        for e in row["events"]
                        if "completion_check" in e
                    ],
                    "error": row.get("grader_error") or row.get("error"),
                    "events": events,
                }
            )
    print(
        path.name,
        sum(t["passed"] for t in trials),
        "verified",
        sum(not t["passed"] and t["stop"] == "done" for t in trials),
        "unverified claims",
        sum(len(t["checks"]) for t in trials),
        "visual checks",
    )
    return {
        "name": " · ".join(first[k] for k in ("model", "mode", "device")),
        "trials": trials,
    }


def write(paths, *, replay=False):
    base = paths[0].parent
    if any(p.parent != base for p in paths):
        raise ValueError("Keep the comparison alongside its sibling run directories")
    tasks = [
        {
            "app": case.spec["app"],
            "lang": lang,
            "request": getattr(case, lang),
            "expected": case.expected,
        }
        for case in CROSS.values()
        for lang in ("en", "da")
    ]
    data = json.dumps(
        {"tasks": tasks, "runs": [review(p, replay=replay) for p in paths]},
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    dest = base / (paths[-1].name + "-review.html")
    template = Path(__file__).with_name("cross_review.html").read_text()
    dest.write_text(template.replace("/*DATA*/", data))
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Repeat every credited action sequence in a fresh guest",
    )
    parser.add_argument("paths", type=Path, nargs="+")
    args = parser.parse_args()
    write([p.resolve() for p in args.paths], replay=args.replay)
