"""Time recorded commands through a native speech helper and the read-only laptop exercises."""

import argparse
import json
import platform
import subprocess as sp
import time
from collections import Counter
from pathlib import Path

import numpy as np

from speech_stream import listen_scored, minimum_score, norm
from workflow_bench import restore
from workflow_practice import Practice

# Separate from the human phrasing exercise. These commands are known to the evaluator.
PROMPTS = {
    "destination": ("Change Oslo to Berlin", "Ret Oslo til Berlin"),
    "highlight": ("Select Rome", "Markér Rome"),
    "station": ("Change Kolding to Odense", "Ret Kolding til Odense"),
    "last-paste": ("Undo what I just dictated", "Fortryd min seneste diktering"),
    "title": ("Make the first paragraph heading one", "Gør første afsnit til overskrift et"),
    "whole": ("Select the whole document", "Markér hele teksten"),
    "phrase": ("Replace The flight with The train", "Erstat The flight med The train"),
    "weekday": ("Change torsdag to fredag", "Ret torsdag til fredag"),
    "itinerary": (
        "Change Oslo to Paris and Rome to London",
        "Ret Oslo til Paris og Rome til London",
    ),
    "two-headings": (
        "Make the first line heading one and the second heading two",
        "Gør første linje til overskrift et og anden linje til overskrift to",
    ),
    "grid": (
        "Insert a table with three rows and four columns",
        "Indsæt en tabel med tre rækker og fire kolonner",
    ),
    "section": (
        "Split the last paragraph in two, make the line above it a heading and put a table below it with three rows and four columns",
        "Del det sidste afsnit i to, gør linjen ovenfor til overskrift og lav en tabel med tre rækker og fire kolonner under den",
    ),
}


def inputs(lang):
    for task, pair in PROMPTS.items():
        yield task, pair[int(lang == "da")], f"recordings/{lang}-{task}.wav"


def make(folder):
    from workflow_speech import synthesize

    (folder / "recordings").mkdir()
    for lang in ("en", "da"):
        for task, prompt, file in inputs(lang):
            synthesize(folder / file, prompt, lang, 1)


def measure(practice, proc, folder, lang, repeat):
    recognition, combined = [], []
    outcomes = Counter()
    exact = 0
    cases = list(inputs(lang))
    listen_scored(proc, folder / cases[0][2])
    for _ in range(repeat):
        for task, phrase, name in cases:
            start = time.perf_counter()
            event, elapsed = listen_scored(proc, folder / name)
            text = event["text"].strip()
            if text and minimum_score(event) >= 0.5:
                status, _ = practice.attempt(task, text)
            else:
                status = "speech_pause"
            combined.append((time.perf_counter() - start) * 1000)
            recognition.append(elapsed)
            outcomes[status] += 1
            exact += int(norm(text) == norm(phrase))

    def timing(values):
        return np.percentile(values, [50, 95]).round(2).tolist()

    return dict(
        recordings=len(cases),
        trials=len(recognition),
        normalized_exact=exact,
        outcomes=dict(outcomes),
        speech_p50_p95_ms=timing(recognition),
        combined_p50_p95_ms=timing(combined),
    )


def main(args):
    folder = args.bundle.resolve()
    config = restore(folder)
    if not all(name in config["sha256"] for _, _, name in inputs(args.lang)):
        raise ValueError("Create a practice bundle with --recordings")
    practice = Practice(folder)
    cmd = [args.helper.resolve(), args.lang, args.model.resolve(), args.vad.resolve(), "--stream"]
    if args.cpu:
        cmd.append("--cpu")
    start = time.perf_counter()
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, text=True, encoding="utf-8") as proc:
        try:
            first = proc.stdout.readline()
            if not first or json.loads(first)["kind"] != "ready":
                raise RuntimeError("speech helper unavailable")
            load_ms = round(1000 * (time.perf_counter() - start))
            report = measure(practice, proc, folder, args.lang, args.repeat)
        finally:
            proc.terminate()
    report.update(
        platform=platform.system(),
        machine=platform.machine(),
        lang=args.lang,
        planner=config["model"],
        speech=args.model.name,
        force_cpu=args.cpu,
        helper_load_ms=load_ms,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("bundle", "helper", "model", "vad"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--lang", choices=("da", "en"), required=True)
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--cpu", action="store_true")
    options = p.parse_args()
    if options.repeat < 1:
        p.error("Repeat must be positive")
    main(options)
