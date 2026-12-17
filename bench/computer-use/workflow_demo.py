"""Build a self-contained replay from four fixed synthetic commands in disposable editors."""

import base64
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

from fetch import ROOT
from workflow_cards import cases
from workflow_exchange import FOLDER, TEXT, clips
from workflow_policy import DEFAULT_SUPPORT
from workflow_speech import recognizer
from workflow_try import recognize, run


def inline(path, mime):
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def trial(proc, lang, index, label):
    wav = [p for p, _ in clips(lang, 0.92)]
    section = index == 0
    if section:
        _, spec, _, target = next(item for item in cases() if item[0] == "section")
        initial = [[s, 0] for s in spec["doc"].splitlines()]
    else:
        recent = (
            " This paragraph isn't ready yet."
            if lang == "en"
            else " Dette afsnit er ikke færdigt endnu"
        )
        spec = dict(app="pad", doc="Daily notes" if lang == "en" else "Agenda", recent=recent)
        target = dict(doc=spec["doc"], selection="__empty_selection__")
        initial = dict(target, doc=spec["doc"] + recent)
    args = SimpleNamespace(
        editor=spec["app"],
        document=spec["doc"],
        dictate=spec["recent"],
        model="small-role",
        device="cpu",
        threshold=0,
        support=DEFAULT_SUPPORT,
        lang=lang,
        speech_floor=0.5,
        answer=None,
        answer_wav=wav[1] if section else None,
        sample=False,
        trace=True,
    )
    command = recognize(proc, wav[index], args.speech_floor)
    if not command:
        raise ValueError(f"Uncertain first turn for {label}. No demo exported.")
    folder, saved = run(args, command, proc)
    row = json.loads((folder / "results.jsonl").read_text())
    steps = row["events"]
    asked = bool(steps) and steps[0]["action"]["op"] == "ask"
    if saved is None:
        raise ValueError("Missing final observation")
    outcome = "Different result"
    if saved == target and row["outcome"] == "done" and (not section or asked):
        outcome = "Verified edit"
    elif saved == initial and all(e["action"]["op"] == "ask" for e in steps):
        outcome = "No input"
    directory = folder / ("workflow-" + lang)
    frames = [
        dict(at=e["at"], action=e["action"], image=inline(directory / f"{i:02}.jpg", "image/jpeg"))
        for i, e in enumerate(steps)
    ]
    frames.append(dict(at=row["ms"], image=inline(directory / "final.jpg", "image/jpeg")))
    return dict(
        label=label,
        lang=lang,
        outcome=outcome,
        frames=frames,
        reason=row.get("reason", ""),
        transcript=row["instruction"],
        command=inline(wav[index], "audio/wav"),
        answer=inline(wav[1], "audio/wav") if section and asked else None,
    )


def main():
    if json.loads((FOLDER / "texts.json").read_text()) != TEXT:
        raise ValueError("Use the built-in exchange fixtures")
    results = []
    with recognizer("en") as proc:
        results.append(trial(proc, "en", 0, "Edit a section"))
        results.append(trial(proc, "en", 2, "Undo dictation"))
    with recognizer("da") as proc:
        results.append(trial(proc, "da", 2, "Danish correction"))
        results.append(trial(proc, "da", 4, "Danish undo"))
    template = Path(__file__).with_name("workflow_demo.html").read_text()
    data = json.dumps(results, ensure_ascii=False).replace("<", "\\u003c")
    dest = Path(tempfile.mkdtemp(dir=ROOT / "runs", prefix="examples-")) / "index.html"
    dest.write_text(template.replace("/* RECORDINGS */", data))
    print(dest)


if __name__ == "__main__":
    os.umask(0o077)
    main()
