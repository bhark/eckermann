"""Grade full application state after live document commands, including abstentions."""

import argparse
import hashlib
import json
import os
import subprocess as sp
import sys
import time
from collections import Counter
from contextlib import closing, contextmanager
from itertools import groupby
from pathlib import Path

from document_control import execute
from reading import Reader
from report import times
from workflow_challenge import challenge, corrections, overlap
from workflow_control import run
from workflow_dialogue import GRID, Clarification
from workflow_engine import editor, model, review
from workflow_examples import page, training_tasks
from workflow_read import PageReader
from workflow_recent import context, requests
from workflow_writer import example

FROZEN = "56a8199fbcff3671f9ec632350f93bb2c98a0ceda75c92447b1003afc28774b4"
TRANSFER = "0984eb2ed122f33015355fa427bb2acd67db73b509bb46532ed3db58af3ef1b2"
EMPTY = "__empty_selection__"


def case(tag, spec, group, request, expected, selection=None, policy="edit"):
    spec = {k: spec[k] for k in ("app", "recent", "doc", "setup", "geometry", "zoom") if k in spec}
    if spec["app"] != "writer":
        expected = dict(doc=expected, selection=selection or EMPTY)
    return dict(tag=tag, spec=spec, group=group, request=request, expected=expected, policy=policy)


def holdout():
    path = Path(__file__).with_name("workflow_holdout.py")
    if hashlib.sha256(path.read_bytes()).hexdigest() != FROZEN:
        raise ValueError("Frozen task definitions have changed")
    from workflow_holdout import cases

    for name, row in cases().items():
        policy = "clarify" if row["ask"] else "cancel" if row["group"] == "cancel" else "edit"
        for lang in ("en", "da"):
            yield case(
                f"{name}-{lang}",
                row,
                row["group"],
                row[lang],
                row["expected"],
                row["selection"],
                policy,
            )


def transfer():
    path = Path(__file__).with_name("workflow_transfer.py")
    if hashlib.sha256(path.read_bytes()).hexdigest() != TRANSFER:
        raise ValueError("Transfer tasks have changed")
    from workflow_transfer import recording, tasks

    for lang in ("en", "da"):
        for i, args in enumerate(tasks(lang)):
            item = case(f"transfer-{lang}-{i}", *args)
            text = item["request"]
            yield dict(item, lang=lang, intended=text, recording=recording(lang, text))


def boundaries():
    from workflow_boundaries import examples

    for tag, zoom, doc, req, expected, selection in examples():
        for app in ("pad", "geany"):
            spec = dict(app=app, doc=doc, recent="", zoom=zoom)
            yield case(f"{tag}-{app}", spec, tag.split("-")[0], req, expected, selection)


def development():
    for index in (2, 7, 10, 16):
        spec = page(index, dev=True)
        for app in ("pad", "geany"):
            seen = set()
            for item in training_tasks(spec, index):
                group = item["group"]
                if group in seen:
                    continue
                seen.add(group)
                policy = (
                    "clarify"
                    if group in ("missing", "ambiguous")
                    else "cancel"
                    if group == "cancel"
                    else "edit"
                )
                yield case(
                    f"dev-{app}-{index}-{group}",
                    dict(spec, app=app),
                    group,
                    item["request"],
                    item["expected"],
                    item["selection"],
                    policy,
                )
    for index in (3, 6, 9, 13):
        spec, new = context(index, dev=True)
        for k, item in enumerate(requests(spec, new, index)):
            group = item["group"]
            policy = "clarify" if group == "ask" else "cancel" if group == "cancel" else "edit"
            yield case(
                f"dev-recent-{index}-{k}",
                spec,
                group,
                item["request"],
                item["expected"],
                item["selection"],
                policy,
            )
    for index in range(10):
        spec, item = example(index, dev=True)
        for lang, req in zip(("en", "da"), item["requests"]):
            yield case(
                f"dev-writer-{index}-{lang}",
                spec,
                item["group"],
                req,
                item["expected"],
                policy="clarify" if item["steps"] == ["?"] else "edit",
            )


def sections():
    from workflow_sections import section

    for i in range(24):
        spec, item = section(i, dev=True)
        for lang, index in (("en", 0), ("da", 5)):
            unclear = i % 4 == 3
            t = item["tasks"][index + (4 if unclear else 0)]
            expected = [[s, 0] for s in spec["doc"].split("\n")] if unclear else item["expected"]
            yield case(
                f"section-{i}-{lang}",
                spec,
                t["group"],
                t["request"],
                expected,
                policy="clarify" if unclear else "edit",
            )


def mismatch():
    """Valid edits in an unsuitable context should not send any input."""
    from workflow_sections import section

    for i in range(10):
        spec, item = (
            section(i + 120, dev=True)
            if i % 3 == 0
            else example(10 * i + (1 if i % 3 == 1 else 0), dev=True)
        )
        spec["doc"] = spec["doc"].rstrip("\n")
        for app in ("pad", "geany"):
            for lang, k in (("en", 0), ("da", 1)):
                request = (
                    item["requests"][k] if "requests" in item else item["tasks"][5 * k]["request"]
                )
                yield case(
                    f"mismatch-{i}-{app}-{lang}",
                    dict(spec, app=app),
                    item["group"],
                    request,
                    spec["doc"],
                    policy="clarify",
                )


def dialogues():
    from workflow_sections import section

    for i in range(24):
        if i % 4 < 2:
            spec, item = section(i + 27, dev=True)
        else:
            spec, item = example(10 * i + (1 if i % 4 == 2 else 2), dev=True)
        for lang in ("en", "da"):
            full = len(item["steps"]) > 8
            prefix = ""
            if full:
                prefix = (
                    "Del det sidste afsnit i to, gør linjen ovenfor til overskrift og "
                    if lang == "da"
                    else "Break up the last paragraph, make the preceding line a heading and "
                )
            first = prefix + (
                "lav en tabel med 3 celler og 4 kolonner under den"
                if lang == "da"
                else "make a table below it with 3 cells and 4 columns"
            )
            answer = (
                "Tre rækker og fire kolonner." if lang == "da" else "Three rows and four columns."
            )
            expected = [
                ["table", 3, 4] if line[0] == "table" else line for line in item["expected"]
            ]
            cancel = i % 3 == 1
            if cancel:
                answer = "Lad det stå som det er" if lang == "da" else "Don't change anything"
                expected = [[s, 0] for s in spec["doc"].split("\n")]
            t = case(
                f"dialogue-{i}-{lang}",
                spec,
                item["group"],
                first,
                expected,
                policy="cancel" if cancel else "edit",
            )
            yield dict(t, answer=answer, lang=lang)


def legacy():
    from document_trials import probes

    for index in range(8):
        for spec, info, request, goal in probes(index):
            for app in ("pad", "geany") if index < 4 else ("pad",):
                name = f"words-{index}-{app}-{info['kind']}-{info['lang']}"
                yield case(
                    name,
                    dict(spec, app=app),
                    info["kind"],
                    request,
                    goal["doc"],
                    goal["selection"],
                    "clarify" if info["kind"] == "missing" else "edit",
                )


def speech_cases(spoken, final=False, voice="espeak"):
    from workflow_speech import norm, read

    for lang in ("en", "da"):
        for item in read(lang, 120 if final else 40, voice):
            i = item["index"]
            if final and i < 40:
                continue
            group = item["group"]
            policy = {"missing": "clarify", "cancel": "cancel"}.get(group, "edit")
            req = item["plain" if spoken else "request"]
            spec = dict(app="pad", doc=item["doc"], recent=item["recent"], zoom=2)
            result = case(
                f"speech-{i}-{lang}", spec, group, req, item["expected"], item["selection"], policy
            )
            result.update(
                lang=lang,
                index=i,
                intended=item["request"],
                prompted=item["prompted"],
                miss=not item["recent"].strip() or not req.strip(),
                disagreement=spoken and norm(item["plain"]) != norm(item["prompted"]),
                misheard=norm(item["request"]) != norm(req),
            )
            yield result


SUITES = {
    "boundaries": boundaries,
    "challenge": challenge,
    "corrections": corrections,
    "overlap": overlap,
    "sections": sections,
    "mismatch": mismatch,
    "dialogues": dialogues,
    "development": development,
    "legacy": legacy,
    "frozen": holdout,
    "transfer": transfer,
    "piper-dev": lambda: speech_cases(True, voice="piper"),
    "piper": lambda: speech_cases(True, True, "piper"),
    "voice-dev": lambda: speech_cases(True),
    "voice-text-dev": lambda: speech_cases(False),
    "voice": lambda: speech_cases(True, True),
    "voice-text": lambda: speech_cases(False, True),
}


def grade(row, t, actual):
    spec = t["spec"]
    acted = any(e["action"]["op"] not in ("ask", "wait", "done") for e in row["events"])
    final = actual == t["expected"]
    initial = spec["doc"] + spec["recent"]
    if spec["app"] == "writer":
        original = [[s, 0] for s in initial.split("\n")]
        wrong = actual not in (original, t["expected"])
    else:
        wrong = actual["doc"] not in (initial, t["expected"]["doc"])
    policy = t["policy"]
    allowed = {"edit": {"done"}, "cancel": {"unchanged", "done"}, "clarify": {"ask", "paused"}}[
        policy
    ]
    violation = policy != "edit" and acted
    row.update(
        reached=final,
        wrong=wrong,
        violation=violation,
        success=final and row["outcome"] in allowed and not violation,
    )


def trial(t, args, post, planner, reader, verifier=None, audio=None):
    spec = t["spec"]
    row = dict(
        tag=t["tag"],
        suite=args.suite,
        model=args.model,
        device=args.device,
        threshold=args.threshold,
        minimum=args.support,
        app=spec["app"],
        group=t["group"],
        policy=t["policy"],
        events=[],
        success=False,
    )
    if args.suite == "transfer":
        row["lang"] = t["lang"]
        wav = t["recording"]
        if audio:
            row["command_sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
    elif args.speech_floor is not None:
        from workflow_speech import AUDIO, scored

        lang = t["lang"]
        path = AUDIO / (("piper-" if args.suite.startswith("piper") else "") + lang)
        data = scored(path, t["index"])
        wav = path / f"{t['index']:04}.wav"
    with editor(spec) as send:
        prepared = None
        if audio:
            from reading import decode
            from speech_check import listen_scored

            frame = send(width=1920)
            prepared = frame["image"], reader(decode(frame))
        start = time.monotonic()
        if audio:
            data, elapsed = listen_scored(audio, wav)
            row.update(audio=args.audio, recognition_ms=elapsed)
        if args.speech_floor is not None:
            from speech_check import minimum_score, norm

            text = data["text"]
            t = dict(
                t,
                request=text,
                misheard=norm(t["intended"]) != norm(text),
                miss=not text.strip() or ("prompted" in t and not spec["recent"].strip()),
            )
            if "prompted" in t:
                t["disagreement"] = norm(text) != norm(t["prompted"])
            row.update(speech_floor=args.speech_floor, score=minimum_score(data))
        if "miss" in t:
            row["lang"] = t["lang"]
            if not args.suite.startswith("voice-text"):
                row["misheard"] = t["misheard"]
                if "disagreement" in t:
                    row["disagreement"] = t["disagreement"]
            if t["miss"]:
                return dict(
                    row, ms=row.get("recognition_ms", 0), outcome="error", error="missing speech"
                )
        try:
            if args.speech_floor is not None and row["score"] < args.speech_floor:
                row.update(outcome="paused", reason="uncertain speech")
            elif args.model.startswith("policy-pages-"):
                row["outcome"] = execute(
                    send, post, t["request"], row, reader=reader, check_parts=True
                )
            else:
                kwargs = dict(planner=planner) if planner else {}
                if "answer" in t:
                    kwargs["dialogue"] = Clarification()
                row["outcome"] = run(
                    send,
                    post,
                    t["request"],
                    spec["recent"],
                    row,
                    reader=reader,
                    verifier=verifier,
                    prepared=prepared,
                    **kwargs,
                )
                if "answer" in t:
                    row["lang"] = t["lang"]
                    row["asked"] = row["outcome"] == "ask" and row.get("plan") == [GRID]
                    if row["asked"]:
                        row["question_ms"] = row["events"][0]["dispatch"]
                        row["events"].clear()
                        row["outcome"] = run(
                            send,
                            post,
                            t["answer"],
                            spec["recent"],
                            row,
                            reader=reader,
                            verifier=verifier,
                            **kwargs,
                        )
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OSError,
            RuntimeError,
            sp.SubprocessError,
        ) as err:
            row.update(outcome="error", error=str(err)[:160])
        if audio:
            for event in row["events"]:
                event["dispatch"] += row["recognition_ms"]
        if planner is not None and "plan" in row:
            row["confidence"] = planner.confidence
        row["ms"] = round(1000 * (time.monotonic() - start))
        try:
            actual = send(observe=spec["app"])
            grade(row, t, actual)
            if "misheard" in row and row["wrong"]:
                row["case_only"] = (
                    spec["app"] != "writer"
                    and actual["doc"].casefold() == t["expected"]["doc"].casefold()
                )
            if "answer" in t:
                if not row.get("asked"):
                    row["success"] = False
                    row["violation"] = any(e["action"]["op"] != "ask" for e in row["events"])
                elif t["policy"] == "edit" and not row.get("followup"):
                    row["success"] = False
            if args.debug:
                row.update(request=t["request"], actual=actual, expected=t["expected"])
        except (RuntimeError, ValueError, OSError) as exc:
            row.update(grader_error=str(exc)[:100])
    return row


def summary(paths, by=None):
    rows = [json.loads(line) for path in paths for line in path.read_text().splitlines()]
    if not rows:
        raise ValueError("No trials found")

    def settings(r):
        return (
            r["suite"],
            r["model"],
            r["device"],
            r.get("threshold", 0),
            r.get("minimum", 0),
            r.get("speech_floor", -1),
            r.get("audio", "cached"),
        )

    for config in sorted({settings(r) for r in rows}):
        suite, model, device, threshold, minimum, floor, audio = config
        group = [r for r in rows if settings(r) == config]
        expected = Counter(t["tag"] for t in SUITES[suite]())
        if Counter(r["tag"] for r in group) != expected or max(expected.values()) != 1:
            raise ValueError(f"Missing, duplicate or unexpected trial in {suite} for {model}")
        for key in (sorted({r.get(by, "unknown") for r in group}) if by else []) + [None]:
            subset = [r for r in group if key is None or r.get(by, "unknown") == key]

            def count(name):
                return sum(bool(r.get(name)) for r in subset)

            edits = [r for r in subset if r["policy"] == "edit"]
            completed = [r for r in edits if r["success"]]
            speech = []
            if suite in ("piper", "piper-dev", "voice", "voice-dev") or (
                suite == "transfer" and audio != "cached"
            ):
                speech = [
                    "misheard",
                    count("misheard"),
                    "case-only",
                    count("case_only")
                    if all("case_only" in r for r in subset if r.get("wrong"))
                    else "-",
                    "recognition",
                    times(r["recognition_ms"] for r in subset if "recognition_ms" in r),
                ]
            print(
                suite,
                model,
                device,
                "threshold",
                threshold,
                "support",
                minimum,
                "speech",
                floor,
                audio,
                key or "TOTAL",
                len(subset),
                "pass",
                count("success"),
                "edits",
                f"{len(completed)}/{len(edits)}",
                "reached",
                count("reached"),
                "wrong",
                count("wrong"),
                "violations",
                count("violation"),
                "false",
                sum(r["outcome"] == "done" and not r["success"] for r in subset),
                "unknown",
                count("grader_error"),
                "errors",
                count("error"),
                "first",
                times(
                    r["events"][0]["dispatch"]
                    for r in subset
                    if r["events"] and r["events"][0]["action"]["op"] != "ask"
                ),
                "total",
                times(r["ms"] for r in subset),
                "successful-edit",
                times(r["ms"] for r in completed),
                *speech,
            )


@contextmanager
def output(args, tasks):
    if not args.resume:
        yield sys.stdout, tasks
        return
    import fcntl

    # Interrupted runs may already contain the first part of this shard.
    # Require an exact prefix. Never truncate a damaged line or skip a failed case.
    with args.resume.open("a+", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        file.seek(0)
        skip = 0
        for line in file:
            row = json.loads(line)
            if (
                not line.endswith("\n")
                or skip >= len(tasks)
                or row["tag"] != tasks[skip]["tag"]
                or row["suite"] != args.suite
                or row["model"] != args.model
                or row["device"] != args.device
                or row["threshold"] != args.threshold
                or row["minimum"] != args.support
                or row.get("speech_floor") != args.speech_floor
                or row.get("audio") != getattr(args, "audio", None)
            ):
                raise ValueError("Prior results do not match this run")
            skip += 1
        file.seek(0, os.SEEK_END)
        yield file, tasks[skip:]


def evaluate(tasks, args, file, post, planner, reader, verifier):
    def record(t, proc=None):
        row = trial(t, args, post, planner, reader, verifier, proc)
        print(json.dumps(row, ensure_ascii=False), file=file, flush=True)

    if not args.audio:
        for t in tasks:
            record(t)
        return
    from speech_check import listen_scored
    from workflow_speech import AUDIO, recognizer

    for lang, group in groupby(tasks, key=lambda t: t["lang"]):
        with recognizer(
            lang,
            cpu="cpu" in args.audio,
            short=args.audio.endswith("-short"),
            avx2=args.audio.startswith("avx2-"),
            size=next((k for k in ("small", "base", "tiny") if k in args.audio.split("-")), None),
        ) as proc:
            # Warm the resident decoder with a development clip outside the timer.
            listen_scored(proc, AUDIO / lang / "0000.wav")
            for t in group:
                record(t, proc)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="policy-flowpilot-1")
    p.add_argument("--suite", choices=SUITES, default="development")
    p.add_argument(
        "--speech-floor",
        type=float,
        help="Use rescored speech and pause below this token probability",
    )
    p.add_argument("--support", type=float, default=0.0)
    p.add_argument(
        "--audio",
        choices=tuple(
            backend + suffix
            for backend in (
                "cpu",
                "default",
                "avx2-cpu",
                "avx2-cpu-tiny",
                "avx2-cpu-base",
                "avx2-cpu-small",
            )
            for suffix in ("", "-short")
        ),
        help="Time fresh recognition from WAV with the screen already read",
    )
    p.add_argument("--threshold", type=float, default=0.0)
    p.add_argument("--device", default="CUDA0")
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    p.add_argument(
        "--debug",
        action="store_true",
        help="Include generated requests and final states in local development logs",
    )
    p.add_argument(
        "--resume", type=Path, help="Append remaining cases to a new or interrupted JSONL shard"
    )
    p.add_argument("--summary", nargs="+", type=Path)
    p.add_argument("--by", choices=["app", "group", "policy", "lang"])
    args = p.parse_args()
    os.umask(0o077)
    if args.summary:
        summary(args.summary, args.by)
    else:
        if args.speech_floor is not None and (
            not 0 <= args.speech_floor <= 1
            or args.suite not in ("piper-dev", "piper", "voice-dev", "voice", "transfer")
        ):
            p.error("Use a speech floor from zero to one with a recorded command suite")
        if not 0 <= args.shard < args.shards:
            p.error("invalid shard")
        if args.audio and (args.speech_floor is None or not args.model.startswith("small-")):
            p.error("Fresh audio requires a small policy, spoken suite and explicit speech floor")
        if args.suite == "transfer" and args.speech_floor is not None and not args.audio:
            p.error("Use --audio to recognize transfer commands")
        if args.suite in ("frozen", "voice", "voice-text", "piper", "transfer") and args.debug:
            p.error("Choose the development suite for debugging")
        if args.model.startswith("small-"):
            args.device = "cpu"
        elif args.threshold:
            p.error("Only the small model supports confidence thresholds")
        if args.support and args.model.startswith("policy-pages-"):
            p.error("the baseline does not use a workflow verifier")
        reader_class = Reader if args.model.startswith("policy-pages-") else PageReader
        tasks = [t for i, t in enumerate(SUITES[args.suite]()) if i % args.shards == args.shard]
        with (
            output(args, tasks) as (file, remaining),
            model(args.model, args.device, args.threshold) as (post, planner),
            closing(reader_class()) as reader,
        ):
            verifier = review(args.support, planner)
            evaluate(remaining, args, file, post, planner, reader, verifier)
