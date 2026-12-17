"""Plan edits for Eckermann's Niri preview. No desktop access or speech recognition."""

import json
import re
import sys

from reading import Word
from workflow_control import check
from workflow_policy import DEFAULT_SUPPORT, target
from workflow_small import Small
from workflow_verifier import Review


def resolve(steps, request, recent, line):
    """Return one exact range. The app independently checks the selection before editing."""
    matches = list(re.finditer(r"\S+", line))
    words = [
        Word(m[0], (m.start() * 3, 0, m.end() * 3, 20), 100, (0,)) for m in matches
    ]
    check(steps, request, recent, words, (1920, 1080))
    if steps == ["ctrl+z"] and recent.strip() and line.endswith(recent):
        return {"start": len(line) - len(recent), "end": len(line), "replacement": ""}
    if len(steps) not in (1, 2) or not steps[0].startswith("@"):
        return None
    if len(steps) == 2 and not steps[1].startswith("="):
        return None
    ordinal, text = target(steps[0])
    hits = list(
        re.finditer(r"(?<!\w)" + re.escape(text) + r"(?!\w)", line, re.IGNORECASE)
    )
    if (
        not hits
        or (not ordinal and len(hits) != 1)
        or (ordinal and len(hits) < max(2, ordinal))
    ):
        return None
    hit = hits[max(0, ordinal - 1)]
    return {
        "start": hit.start(),
        "end": hit.end(),
        "replacement": steps[1][1:] if len(steps) == 2 else None,
    }


def plan(planner, review, request, recent, line):
    if not line.strip() or len(line) > 512 or len(line.splitlines()) != 1:
        return None
    if not line.endswith(recent):
        recent = ""
    steps = planner.predict(request, recent, [line])
    try:
        edit = resolve(steps, request, recent, line)
    except ValueError:
        return None
    if edit and not review(request, steps, {}):
        return edit
    return None


if __name__ == "__main__":
    planner = Small("small-role")
    review = Review(DEFAULT_SUPPORT, encoder=planner.encoder)
    for message in sys.stdin:
        print(json.dumps(plan(planner, review, **json.loads(message))), flush=True)
