"""Try text or recorded commands in an isolated editor. Optionally keep a local replay."""

import argparse
import base64
import json
import os
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

from fetch import ROOT
from replay import replay
from workflow_dialogue import GRID, Clarification
from workflow_engine import editor, engine, sample
from workflow_policy import DEFAULT_SUPPORT


def recognize(proc, wav, minimum):
    from speech_check import listen_scored, minimum_score

    event, ms = listen_scored(proc, wav)
    if not event["text"].strip() or minimum_score(event) < minimum:
        return None
    print("Recognized", event["text"], ms, "ms")
    return event["text"]


def run(args, request, proc=None):
    doc = sample(args.editor, args.lang) if args.sample else args.document
    spec = dict(app=args.editor, doc=doc, recent=args.dictate)
    trace = None
    tag = "workflow-" + args.lang
    if args.trace:
        base = ROOT / "runs"
        base.mkdir(exist_ok=True, parents=True)
        trace = Path(tempfile.mkdtemp(dir=base, prefix="workflow-"))
        (trace / tag).mkdir()
    with (
        engine(args.model, args.device, args.threshold, args.support) as (command, _),
        editor(spec) as send,
    ):
        row = dict(events=[])
        last = None

        def monitor(**payload):
            nonlocal last
            if trace and "action" in payload:
                i = len(row["events"]) - 1
                (trace / tag / f"{i:02}.jpg").write_bytes(base64.b64decode(last["image"]))
            answer = send(**payload)
            if trace and "width" in payload:
                last = answer
            return answer

        start = time.monotonic()
        dialogue = Clarification()
        result = command(monitor, request, args.dictate, row, dialogue=dialogue)
        if (args.answer or args.answer_wav) and result == "ask" and row.get("plan") == [GRID]:
            print(row["events"][-1]["action"]["text"])
            if trace:
                (trace / tag / "00.jpg").write_bytes(base64.b64decode(last["image"]))
            reply = args.answer or recognize(proc, args.answer_wav, args.speech_floor)
            if not reply:
                row["reason"] = "Uncertain answer. Repeat the full command."
                result = "paused"
            else:
                elapsed = round(1000 * (time.monotonic() - start))
                result = command(monitor, reply, args.dictate, row, dialogue=dialogue)
                for event in row["events"][1:]:
                    event["dispatch"] += elapsed
                request += " / " + reply
        row.update(outcome=result, ms=round(1000 * (time.monotonic() - start)))
        if trace:
            final = send(width=1920)
            (trace / tag / "final.jpg").write_bytes(base64.b64decode(final["image"]))
            for i, event in enumerate(row["events"]):
                event["at"] = event["dispatch"]
                action = event["action"]
                if action["op"] == "ask" and not (trace / tag / f"{i:02}.jpg").exists():
                    (trace / tag / f"{i:02}.jpg").write_bytes(base64.b64decode(last["image"]))
                # Replay expects positions normalized to a thousand units.
                for field in ("x", "x2", "y", "y2"):
                    if field in action:
                        action[field] = round(
                            action[field] * 1000 / (1919 if field.startswith("x") else 1079)
                        )
            row.update(
                case="workflow", lang=args.lang, custom=True, instruction=request, success=None
            )
            (trace / "results.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n")
            replay(trace)
            print(trace / "replay.html")
        print(result, row.get("reason", ""), row["ms"], "ms")
        print("Plan", json.dumps(row.get("plan"), ensure_ascii=False))
        if result == "ask":
            print(row["events"][-1]["action"]["text"])
        actual = None
        try:
            actual = send(observe=args.editor)
            print("Document", json.dumps(actual, ensure_ascii=False))
        except (RuntimeError, ValueError):
            print("The editor could not save a final observation")
        return trace, actual


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="small-role")
    p.add_argument("--device", default="cpu")
    p.add_argument("--speech-floor", type=float, default=0.5)
    p.add_argument("--support", type=float, default=DEFAULT_SUPPORT)
    p.add_argument("--threshold", type=float, default=0.0)
    p.add_argument("--lang", choices=("da", "en"), default="en")
    p.add_argument("--editor", choices=("pad", "geany", "writer"), default="pad")
    response = p.add_mutually_exclusive_group()
    response.add_argument("--answer", help="Answer a question about missing table dimensions")
    response.add_argument("--answer-wav", type=Path, help="Recorded answer to a table question")
    p.add_argument("--trace", action="store_true")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--sample", action="store_true")
    source.add_argument("--document", default="")
    p.add_argument("--dictate", default="")
    command = p.add_mutually_exclusive_group(required=True)
    command.add_argument("--text")
    command.add_argument("--wav", type=Path)
    a = p.parse_args()
    if not 0 <= a.support <= 1 or not 0 <= a.threshold <= 1 or not 0 <= a.speech_floor <= 1:
        p.error("Expected thresholds between 0 and 1")
    os.umask(0o077)
    if a.text is not None and not a.text.strip():
        p.error("Empty command")
    from workflow_speech import recognizer

    with recognizer(a.lang) if a.wav or a.answer_wav else nullcontext() as proc:
        text = a.text or recognize(proc, a.wav, a.speech_floor)
        if not text:
            p.exit(0, "Uncertain speech. Please repeat the command. No input sent.\n")
        run(a, text, proc)
