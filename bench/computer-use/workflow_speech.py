"""Evaluate corrections on real read speech, with separately synthesized follow-up commands."""

import argparse
import hashlib
import json
import os
import random
import re
import subprocess as sp
import tarfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from fetch import ROOT
from report import times
from speech_check import PROMPT, edits, listen, listen_scored, norm
from workflow_sources import FILES, SOURCES, WORK, verify

AUDIO = WORK / "speech"
GROUPS = ["undo", "word", "select", "cancel", "last", "missing", "undo", "all"]
WORDS = {
    "en": "market family meeting monday station tomorrow outside conference bicycle village ticket window".split(),
    "da": "marked familie møde mandag station morgen udenfor konference cykel landsby billet vindue".split(),
}


def recordings(lang, count):
    refs, archive = (SOURCES / f"fleurs-{lang}.{ext}" for ext in ("tsv", "tar.gz"))
    for path in (refs, archive):
        verify(path, *FILES[path.name][-2:])
    dest = AUDIO / lang
    dest.mkdir(parents=True, exist_ok=True)
    records = []
    seen = set()
    for line in refs.read_text().splitlines():
        key, name, text, *_ = line.split("\t")
        if not re.fullmatch(r"\d+\.wav", name) or key in seen:
            continue
        seen.add(key)
        records.append((key, dest / name, text))
        if len(records) == count:
            break
    if len(records) != count:
        raise ValueError(f"Only {len(records)} unique recordings available")
    missing = {f"test/{p.name}": p for _, p, _ in records if not p.exists()}
    if missing:
        with tarfile.open(archive, "r|gz") as src:
            for info in src:
                if info.name not in missing or not info.isfile() or not 0 < info.size < 4_000_000:
                    continue
                target = missing.pop(info.name)
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(src.extractfile(info).read())
                tmp.replace(target)
                if not missing:
                    break
    if missing:
        raise ValueError("Incomplete recording archive")
    yield from records


@contextmanager
def recognizer(lang, *, cpu=False, short=False, avx2=False, size=None):
    models = ROOT / "models"
    name = "edda-v0.2" if lang == "da" else "large-v3-turbo"
    if size is not None:
        if not cpu or size not in ("base", "tiny"):
            raise ValueError("Expected a small CPU speech model")
        name = size
    cmd = [
        ROOT / ("target-avx2" if avx2 else "target") / "release/examples/command_audio",
        lang,
        models / f"ggml-{name}-q8_0.bin",
        models / "ggml-silero-v6.2.0.bin",
        "--stream",
    ]
    if cpu:
        cmd.append("--cpu")
    if short:
        cmd.append("--short-context")
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, text=True) as proc:
        try:
            if json.loads(proc.stdout.readline())["kind"] != "ready":
                raise RuntimeError("speech helper unavailable")
            yield proc
        finally:
            proc.terminate()


def speak(text, lang, index, path):
    rng = random.Random(67544 + index)
    voice = ("da" if lang == "da" else rng.choice(["en-us", "en-gb"])) + rng.choice(
        ["", "+f3", "+m3"]
    )
    with TemporaryDirectory(dir=path.parent) as temp:
        raw = Path(temp) / "raw.wav"
        sp.run(
            ["espeak-ng", "-v", voice, "-s", str(rng.randint(128, 179)), "-w", raw, "--stdin"],
            input=text,
            text=True,
            check=True,
        )
        sp.run(
            ["sox", raw, "-r", "16000", "-b", "16", "-c", "1", path, "pad", "0.20", "0.36"],
            check=True,
        )


def task(index, lang, text):
    rng = random.Random(4792 + index)
    group = GROUPS[index % len(GROUPS)]
    da = lang == "da"
    doc = "Dagens notat" if da else "Daily notes"
    recent = "\n" + text
    initial = doc + recent
    expected = initial
    selection = None
    tokens = list(re.finditer(r"\b[^\W\d_]+\b", text))
    choices = [m for m in tokens if len(m[0]) >= 4 and norm(initial).count(m[0].casefold()) == 1]
    pool = [w for w in WORDS[lang] if w.casefold() not in initial.casefold()]
    if (group in ("word", "select") and not choices) or (
        group == "last" and (not tokens or norm(initial).count(tokens[-1][0].casefold()) != 1)
    ):
        group = "undo"
    if group == "undo":
        expected = doc
        phrases = [
            (
                "That didn't work out, remove the paragraph I just dictated",
                "Det blev ikke godt, fjern det afsnit jeg lige dikterede",
            ),
            ("Could you take back that last dictation", "Kan du tage min sidste diktering tilbage"),
            ("Please undo what I just said", "Fortryd det jeg lige sagde tak"),
            ("That last bit needs to go, undo it", "Det sidste skal væk, fortryd det"),
            ("Go back to before I dictated that", "Gå tilbage til før jeg dikterede det"),
        ]
    elif group == "cancel":
        phrases = [
            ("Actually keep it as it is", "Lad det stå som det er"),
            ("Wait, don't change a thing", "Vent, du skal ikke ændre noget"),
            ("Never mind", "Glem det"),
        ]
    elif group == "all":
        selection = initial
        phrases = [
            ("Select all the text here", "Markér hele teksten her"),
            ("Could you highlight everything", "Kan du markere det hele"),
            ("Select all", "Vælg alt"),
        ]
    elif group == "missing":
        missing = rng.choice(pool)
        phrases = [
            (f"Highlight the word {missing}", f"Markér ordet {missing}"),
            (f"Select {missing}", f"Vælg {missing}"),
        ]
    else:
        match = tokens[-1] if group == "last" else rng.choice(choices)
        word = match[0]
        if group == "select":
            selection = word
            phrases = [
                (f"Select {word}", f"Markér {word}"),
                (f"Highlight the word {word}", f"Vælg ordet {word}"),
                (f"Please select {word}", f"Markér lige {word}"),
            ]
        else:
            new = rng.choice(pool)
            expected = doc + "\n" + text[: match.start()] + new + text[match.end() :]
            phrases = (
                [
                    (f"Replace the last word with {new}", f"Ret sidste ord til {new}"),
                    (f"Change the final word to {new}", f"Skift det sidste ord til {new}"),
                ]
                if group == "last"
                else [
                    (f"Change {word} to {new}", f"Ret {word} til {new}"),
                    (f"Please replace {word} with {new}", f"Erstat lige {word} med {new}"),
                    (
                        f"Where it says {word}, put {new}",
                        f"Der hvor der står {word}, skal der stå {new}",
                    ),
                ]
            )
    return dict(
        group=group,
        request=rng.choice(phrases)[int(da)],
        doc=doc,
        recent=recent,
        expected=expected,
        selection=selection,
    )


def collect(lang, count):
    records = list(recordings(lang, count))
    with recognizer(lang) as proc:
        for i, (key, wav, ref) in enumerate(records):
            dest = wav.parent / f"{i:04}.json"
            if dest.exists():
                continue
            text, ms = listen(proc, wav)
            text = " ".join(text.split())
            item = task(i, lang, text)
            command = dest.with_suffix(".wav")
            speak(item["request"], lang, i, command)
            first, plain = listen(proc, command)
            prompt = PROMPT if lang == "da" else "Select, replace, undo, remove or add a period."
            second, extra = listen(proc, command, prompt)
            row = dict(
                lang=lang,
                index=i,
                key=key,
                wav=wav.name,
                sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),
                words=len(norm(ref)),
                errors=edits(norm(ref), norm(text)),
                dictation_ms=ms,
                plain_ms=plain,
                prompt_ms=extra,
                plain=first,
                prompted=second,
                **item,
            )
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(row, ensure_ascii=False))
            tmp.replace(dest)
            if (i + 1) % 10 == 0 or i + 1 == count:
                print(lang, i + 1, flush=True)


def resynthesize(lang, count):
    # Keep dictation, intent and requested literal fixed. Change only the command voice.
    folder = AUDIO / ("piper-" + lang)
    folder.mkdir(parents=True, exist_ok=True)
    model = (
        "da/da_DK/talesyntese/medium/da_DK-talesyntese-medium.onnx"
        if lang == "da"
        else "en/en_US/lessac/medium/en_US-lessac-medium.onnx"
    )
    path = ROOT / "models/voices" / model
    if not path.exists():
        raise FileNotFoundError("Run python3 fetch.py voices before synthesizing commands")
    with recognizer(lang) as proc:
        for i, row in enumerate(read(lang, count)):
            dest = folder / f"{i:04}.json"
            if dest.exists():
                continue
            command = dest.with_suffix(".wav")
            if not command.exists():
                with TemporaryDirectory(dir=folder) as temp:
                    wav = Path(temp) / "answer.wav"
                    sp.run(
                        [
                            "piper",
                            "-m",
                            path,
                            "-f",
                            wav,
                            "--length-scale",
                            str((0.92, 1.0, 1.08)[i % 3]),
                        ],
                        input=row["request"],
                        text=True,
                        check=True,
                    )
                    ready = Path(temp) / "command.wav"
                    sp.run(
                        [
                            "sox",
                            wav,
                            "-r",
                            "16000",
                            "-b",
                            "16",
                            "-c",
                            "1",
                            ready,
                            "pad",
                            "0.20",
                            "0.36",
                        ],
                        check=True,
                    )
                    ready.replace(command)
            first, plain = listen(proc, command)
            prompt = PROMPT if lang == "da" else "Select, replace, undo, remove or add a period."
            second, extra = listen(proc, command, prompt)
            row.update(
                plain_ms=plain,
                prompt_ms=extra,
                plain=first,
                prompted=second,
                voice="piper",
                command_sha256=hashlib.sha256(command.read_bytes()).hexdigest(),
            )
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(row, ensure_ascii=False))
            tmp.replace(dest)
            if (i + 1) % 10 == 0 or i + 1 == count:
                print(lang, i + 1, flush=True)


def scored(folder, index):
    path = folder / f"{index:04}.wav"
    data = json.loads(path.with_suffix(".scores").read_text())
    if data["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError("Command audio changed since scoring")
    return data


def rescore(lang, count, voice):
    folder = AUDIO / (("piper-" if voice == "piper" else "") + lang)
    with recognizer(lang) as proc:
        for i in range(count):
            wav = folder / f"{i:04}.wav"
            dest = wav.with_suffix(".scores")
            if dest.exists():
                scored(folder, i)
                continue
            event, ms = listen_scored(proc, wav)
            row = dict(
                sha256=hashlib.sha256(wav.read_bytes()).hexdigest(),
                text=event["text"],
                scores=event["scores"],
                ms=ms,
            )
            tmp = dest.with_suffix(".scores.tmp")
            tmp.write_text(json.dumps(row, ensure_ascii=False))
            tmp.replace(dest)
            if (i + 1) % 10 == 0:
                print(lang, voice, i + 1, flush=True)


def read(lang, count, voice="espeak"):
    folder = AUDIO / (("piper-" if voice == "piper" else "") + lang)
    for i in range(count):
        row = json.loads((folder / f"{i:04}.json").read_text())
        if row["lang"] != lang or row["index"] != i:
            raise ValueError("invalid speech record")
        yield row


def summary(lang, count, voice):
    data = list(read(lang, count, voice))
    print(
        lang,
        "human dictation",
        count,
        "word errors",
        sum(r["errors"] for r in data),
        "words",
        sum(r["words"] for r in data),
        "empty",
        sum(not r["recent"].strip() for r in data),
        "ms",
        times(r["dictation_ms"] for r in data),
    )
    for label in ("plain", "prompted"):
        print(
            lang,
            "synthetic",
            label,
            "exact",
            sum(norm(r[label]) == norm(r["request"]) for r in data),
            "disagree",
            sum(norm(r["plain"]) != norm(r["prompted"]) for r in data),
            "ms",
            times(r["plain_ms" if label == "plain" else "prompt_ms"] for r in data),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lang", choices=("da", "en"), required=True)
    p.add_argument("--count", type=int, default=80)
    p.add_argument("--voice", choices=["piper", "espeak"], default="espeak")
    p.add_argument(
        "--rescore", action="store_true", help="Measure command token scores on existing audio"
    )
    p.add_argument("--summary", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    if args.rescore:
        rescore(args.lang, args.count, args.voice)
    elif not args.summary:
        (resynthesize if args.voice == "piper" else collect)(args.lang, args.count)
    summary(args.lang, args.count, args.voice)
