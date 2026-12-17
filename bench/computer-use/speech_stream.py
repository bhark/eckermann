"""Send recorded audio to a resident local recognizer without starting microphone capture."""

import json
import re
import time


def norm(text):
    return re.findall(r"\w+", text.casefold())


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
