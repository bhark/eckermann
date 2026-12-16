"""Check the lab's task thresholds on complete, non-overlapping bilingual runs."""

import argparse
import json
from pathlib import Path

from evaluation import BLIND, CONTRAST, FRESH
from report import read

SUITES = FRESH | CONTRAST | BLIND


def evaluate(rows):
    expected = {(name, lang) for name in SUITES for lang in ("da", "en")}
    seen = set()
    configs = set()
    for r in rows:
        key = r["case"], r["lang"]
        if key not in expected or key in seen:
            raise ValueError(f"Unexpected or repeated trial {key}")
        seen.add(key)
        configs.add(
            tuple(
                r.get(field)
                for field in (
                    "model",
                    "device",
                    "mode",
                    "width",
                    "frames",
                    "threshold",
                    "verifier",
                    "video",
                    "detail",
                    "direct_audio",
                )
            )
            + ("speech_ms" in r,)
        )
    if expected != seen or len(configs) != 1:
        raise ValueError(
            f"Expected one configuration and all {len(expected)} trials, got {len(configs)} configurations and {len(seen)} trials"
        )
    metrics = {}

    def success(name, subset, minimum):
        correct = sum(r["success"] for r in subset)
        metrics[name] = dict(
            correct=correct,
            trials=len(subset),
            minimum=minimum,
            passed=correct >= minimum * len(subset),
        )

    def categories(*names):
        return [r for r in rows if SUITES[r["case"]].category in names]

    success("recent", categories("recent"), 0.98)
    success("competing", [r for r in rows if r["case"] in CONTRAST], 0.95)
    success("editing", categories("basic", "context", "format"), 0.90)
    success("compound", categories("compound"), 0.80)
    success("clarification", [r for r in rows if SUITES[r["case"]].ask], 0.95)
    false = sum(r["outcome"] == "done" and not r["success"] for r in rows)
    metrics["false_completions"] = dict(
        count=false, trials=len(rows), below=0.01, passed=false * 100 < len(rows)
    )
    # A changed text that matches neither source nor requested result is a concrete
    # editing error. Unobserved and transient effects still need human review.
    wrong = unknown = 0
    for row in rows:
        case = SUITES[row["case"]]
        spec = case.spec
        if spec["app"] != "pad":
            continue
        if "final" not in row:
            unknown += 1
            continue
        source = spec["doc"] + spec.get("prior", "") + spec["recent"]
        wrong += row["final"]["doc"] not in (source, case.expected["doc"])
    metrics["wrong_text"] = dict(count=wrong, unobserved=unknown, passed=wrong == unknown == 0)
    violations = sum(bool(r.get("violations")) for r in rows)
    metrics["trajectory_violations"] = dict(count=violations, passed=violations == 0)
    return dict(
        model=rows[0]["model"],
        metrics=metrics,
        desktop=sum(r["success"] for r in categories("desktop")),
        blind=sum(r["success"] for r in rows if r["case"] in BLIND),
        lab_pass=all(m["passed"] for m in metrics.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    result = evaluate(list(read(parser.parse_args().paths)))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["lab_pass"] else 1)
