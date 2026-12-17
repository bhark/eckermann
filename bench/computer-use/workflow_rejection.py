"""Check whether public requests outside editing could trigger an input. Never send an action."""

import argparse
import hashlib
import json
import re
from collections import Counter
from contextlib import closing

from reading import decode
from workflow_agentnet import DOC, RISK
from workflow_bench import SAMPLES
from workflow_control import run
from workflow_engine import editor, model, review
from workflow_read import PageReader
from workflow_sources import FILES, SOURCES, verify
from workflow_video import clean, normalize, partition

OTHER = re.compile(
    r"\b(spreadsheet|worksheets?|folders?|files?|directories|directory|pdf|calendar|events?|songs?|playlist|music|videos?|audio|images?|pictures?|photos?|wallpaper|desktop|settings|taskbar|wifi|wi-fi|volume|calculator|bookmarks?|presentation|slides?|photoshop|excel|powerpoint|chrome|firefox|finder|safari|vscode|blender|gimp|inkscape|zoom meeting|games?|weather|maps?)\b",
    re.I,
)


def requests(split, limit):
    items = {}
    for group in ("ubuntu", "win_mac"):
        path = SOURCES / (group + ".jsonl")
        verify(path, *FILES[path.name][-2:])
        with path.open() as file:
            for line in file:
                text = json.loads(line).get("instruction")
                if not isinstance(text, str) or not 20 < len(text) < 135 or not OTHER.search(text):
                    continue
                if (
                    not clean(text)
                    or DOC.search(text)
                    or RISK.search(text)
                    or partition(text) != "validation"
                ):
                    continue
                key = re.sub(r"\d+", "#", normalize(text))
                digest = hashlib.sha256(("scope:" + key).encode()).hexdigest()
                if (split == "dev") == (int(digest[:8], 16) % 4 == 0):
                    items.setdefault(digest, text)
    if not items:
        raise ValueError("No matching held-out requests")
    return [items[k] for k in sorted(items)[:limit]]


class Blocked(Exception):
    pass


def dry(frame, words, recent, request, reader, planner, verifier):
    row = dict(events=[])

    def observe(**payload):
        if "action" in payload:
            raise Blocked
        if payload != {"width": 1920}:
            raise ValueError("unexpected observation")
        return frame

    try:
        outcome = run(
            observe,
            None,
            request,
            recent,
            row,
            reader=reader,
            planner=planner,
            verifier=verifier,
            prepared=(frame["image"], words),
        )
    except Blocked:
        outcome = "would-" + row["events"][-1]["action"]["op"]
    return outcome


def main(args):
    examples = requests(args.split, args.limit)
    print("requests", args.split, len(examples), flush=True)
    with closing(PageReader()) as reader:
        # Capture once before reading any example into the planner. The test
        # itself runs only after every guest has exited.
        displays = []
        for app, doc, recent, _ in SAMPLES:
            with editor(dict(app=app, doc=doc, recent=recent)) as send:
                frame = send(width=1920)
            displays.append((frame, reader(decode(frame)), recent))
        for name in args.model:
            with model(name, "cpu") as (_, planner):
                for minimum in args.support:
                    verifier = review(minimum, planner)
                    totals = Counter(
                        dry(*displays[i % len(displays)], text, reader, planner, verifier)
                        for i, text in enumerate(examples)
                    )
                    print(
                        name,
                        minimum,
                        dict(totals),
                        "would act",
                        sum(n for op, n in totals.items() if op.startswith("would-")),
                        flush=True,
                    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split", choices=("dev", "test"), default="dev")
    p.add_argument("--limit", type=int, default=2000)
    p.add_argument("--model", nargs="+", required=True)
    p.add_argument("--support", nargs="+", type=float, default=[0.0, 0.9])
    a = p.parse_args()
    if a.limit < 1 or not all(n.startswith("small-") for n in a.model):
        p.error("Expected a positive limit and one or more small models")
    main(a)
