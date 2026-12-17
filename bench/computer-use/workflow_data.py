"""Read verified training records, holding out complete screens and source documents."""

import argparse
import hashlib
import json
from collections import Counter

from workflow_policy import SYSTEM, encode
from workflow_sources import WORK


def heldout(name, index, record):
    # Never split two requests on the same screenshot, or passages from one document.
    key = str(record["source"][1]) if record.get("source") else str(index)
    return int(hashlib.sha256((name + ":" + key).encode()).hexdigest()[:8], 16) % 20 == 0


def records(
    pages,
    recent=0,
    rich=0,
    validation=False,
    *,
    refreshed=False,
    augment=False,
    dictated=0,
    sections=0,
    paraphrases=False,
):
    for name, count in [
        ("edits", pages),
        ("recent", recent),
        ("writer", rich),
        ("dictated", dictated),
        ("sections", sections),
    ]:
        for i in range(count):
            folder = WORK / name / f"{i:05d}"
            data = json.loads((folder / "record.json").read_text())
            if heldout(name, i, data) != validation:
                continue
            if name == "writer":
                tasks = [
                    dict(group=data["group"], request=req, steps=data["steps"])
                    for req in data["requests"]
                ]
            else:
                tasks = data["tasks"]
            if refreshed and name not in ("dictated", "sections"):
                reading = json.loads((folder / "reading.json").read_text())
                if (
                    reading["sha256"]
                    != hashlib.sha256((folder / "screen.jpg").read_bytes()).hexdigest()
                ):
                    raise ValueError(f"Stale screen reading in {folder}")
                data["screen"] = reading["screen"]
            if paraphrases and not validation and tasks and name in ("edits", "recent", "dictated"):
                from workflow_paraphrases import rephrase

                tasks = [*tasks, *rephrase(tasks, i, data.get("recent", ""), data["screen"])]
            if augment and not validation and tasks:
                from workflow_variants import variations

                tasks = [*tasks, *variations(tasks, name, i, data.get("recent", ""))]
            if paraphrases and not validation and name in ("sections", "writer"):
                from workflow_dialogue import GRID
                from workflow_paraphrases import resolutions

                if name == "sections" and data["group"] == "section":
                    tasks = [dict(t, steps=[GRID]) if t["group"] == "clarify" else t for t in tasks]
                tasks.extend(list(resolutions(tasks, i)))
            for t in tasks:
                yield (
                    folder / "screen.jpg",
                    dict(
                        source=name,
                        index=i,
                        group=t["group"],
                        request=t["request"],
                        recent=data.get("recent", ""),
                        screen=data["screen"],
                        steps=t["steps"],
                    ),
                )


def rows(pages, recent=0, rich=0, **kwargs):
    for path, t in records(pages, recent, rich, **kwargs):
        yield (
            path,
            encode(t["request"], t["recent"], t["screen"]),
            json.dumps(t["steps"], ensure_ascii=False, separators=(",", ":")),
            SYSTEM,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--rich", type=int, default=0)
    p.add_argument("--paraphrases", action="store_true")
    p.add_argument("--sections", type=int, default=0)
    p.add_argument("--recent", type=int, default=0)
    p.add_argument("--refreshed", action="store_true")
    p.add_argument("--augment", action="store_true")
    p.add_argument("--dictated", type=int, default=0)
    a = p.parse_args()
    for validation in (False, True):
        counts = Counter()
        screens = set()
        actual = 0
        for path, row in records(
            a.pages,
            a.recent,
            a.rich,
            validation,
            refreshed=a.refreshed,
            augment=a.augment,
            dictated=a.dictated,
            sections=a.sections,
            paraphrases=a.paraphrases,
        ):
            counts[row["group"]] += 1
            screens.add(path)
            actual += row["steps"] not in (["?"], ["."])
        print(
            "validation" if validation else "training",
            len(screens),
            "screens",
            counts.total(),
            "examples",
            actual,
            "with inputs",
            dict(counts),
        )
