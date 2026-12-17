"""Replay synthetic speech through the focused window and grade the isolated editor."""

import argparse
import hashlib
import json
import os
import queue
import time
import tkinter as tk
from types import SimpleNamespace

from session import Window
from speech_check import listen_scored
from video import Video
from workflow_cards import cases
from workflow_engine import editor
from workflow_policy import DEFAULT_SUPPORT
from workflow_sources import WORK
from workflow_speech import recognizer, synthesize

TEXT = {
    "en": [
        "In the last section, break the paragraph up. Then make the line above that a header, and make a table below it with three cells and four columns.",
        "Three rows and four columns.",
        "That did not work so well, remove that paragraph, please.",
        "Don't change anything.",
        "Undo what I just dictated.",
        "This paragraph isn't ready yet.",
    ],
    "da": [
        "Del det sidste afsnit i to, gør linjen ovenfor til overskrift og lav en tabel med tre celler og fire kolonner under den.",
        "Tre rækker og fire kolonner.",
        "Det gik ikke så godt, fjern lige det afsnit tak.",
        "Lad det stå som det er.",
        "Fortryd min seneste diktering.",
        "Dette afsnit er ikke færdigt endnu.",
    ],
}
QUESTIONS = {"en": "How many rows and columns?", "da": "Hvor mange rækker og kolonner?"}
LENGTHS = (0.92, 1, 1.08)
SCRIPTS = {"section": (0, 1), "cancel": (0, 3), "correction": (2,), "short": (4,)}
FOLDER = WORK / "spoken-examples"


def clips(lang, length):
    for i, text in enumerate(TEXT[lang]):
        yield FOLDER / f"{lang}-{length}-{i}.wav", text


def make():
    FOLDER.mkdir(parents=True, exist_ok=True)
    metadata = FOLDER / "texts.json"
    if metadata.exists() and json.loads(metadata.read_text()) != TEXT:
        raise ValueError("Different speech fixtures already exist")
    metadata.write_text(json.dumps(TEXT, ensure_ascii=False))
    for lang in TEXT:
        for length in LENGTHS:
            for path, text in clips(lang, length):
                if not path.exists():
                    synthesize(path, text, lang, length)


def grade(group, lang, messages, actions, saved, initial, target):
    if group in ("section", "cancel"):
        asked = len(messages) == 2 and messages[0] == QUESTIONS[lang] and actions[0] == []
        if group == "cancel":
            left = "Ingen ændringer" if lang == "da" else "Left unchanged"
            return asked and messages[-1] == left and not actions[1] and saved == initial
        return asked and messages[-1] == "Check the result" and saved == target
    if group == "retry" and len(messages) == 2:
        return (
            actions == [[], ["ctrl+z"]] and messages[-1] == "Check the result" and saved == target
        )
    return messages == ["Check the result"] and actions == [["ctrl+z"]] and saved == target


def exchange(args, group, audio):
    _, spec, _, target = next(item for item in cases() if item[0] == "section")
    initial = [[line, 0] for line in spec["doc"].splitlines()]
    plain = group in ("correction", "short", "retry")
    if plain:
        spec = dict(app="pad", doc="Agenda", recent="")
        target = dict(doc=spec["doc"], selection="__empty_selection__")
        initial = dict(target, doc=spec["doc"] + audio[5]["text"].strip())
    messages, actions, sent = [], [], []
    with editor(spec) as send, Video(send, 1920, None, "") as video:

        def monitor(**payload):
            if "action" in payload:
                action = payload["action"]
                sent.append(action.get("key", action["op"]))
            return send(**payload)

        root = tk.Tk()
        root.withdraw()
        events = queue.Queue()
        window = Window(root, args, monitor, video, lambda _: None, events)
        key = SimpleNamespace(keysym=args.key)
        try:
            window.receive(dict(kind="ready"))
            window.press(key)
            window.finish(time.monotonic())
            if plain:
                window.receive(dict(audio[5], kind="dictation", id=window.session))
                time.sleep(0.48)
            turns = (2, 4) if group == "retry" else SCRIPTS[group]
            for i in turns:
                sent.clear()
                window.press(key)
                time.sleep((args.hold_ms + 50) / 1000)
                window.finish(time.monotonic())
                window.receive(dict(audio[i], id=window.session, turn=window.turn))
                while window.busy:
                    window.receive(events.get(timeout=40))
                messages.append(window.detail.get())
                actions.append(sent.copy())
                if i == 0 and messages[-1] != QUESTIONS[args.lang]:
                    break
                # Only simulate a second, shorter command after an explicit request
                # for clarification with no input. Never retry a partial edit.
                if group == "retry" and (
                    sent
                    or messages[-1]
                    not in (
                        "Prøv igen med hele ændringen og målet",
                        "Repeat the full change and name the target",
                    )
                ):
                    break
            video.enabled.clear()
            saved = send(observe=spec["app"])
        finally:
            window.operator.close()
            root.destroy()
    ok = grade(group, args.lang, messages, actions, saved, initial, target)
    return dict(
        success=ok,
        messages=messages,
        actions=actions,
        wrong=saved != initial and saved != target,
        violation=group == "cancel" and any(actions),
        clips=[audio[i]["sha256"] for i in (((5,) if plain else ()) + turns[: len(messages)])],
    )


def main(model, retry):
    if json.loads((FOLDER / "texts.json").read_text()) != TEXT:
        raise ValueError("Run --make with the matching fixtures")
    for lang in TEXT:
        args = SimpleNamespace(
            model=model,
            lang=lang,
            device="cpu",
            support=DEFAULT_SUPPORT,
            speech_floor=0.5,
            hold_ms=300,
            key="F2",
        )
        with recognizer(lang) as proc:
            for length in LENGTHS:
                audio = []
                for wav, _ in clips(lang, length):
                    event, _ = listen_scored(proc, wav)
                    if not event["text"].strip():
                        raise ValueError(f"No speech recognized in {wav.name}")
                    event["sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
                    audio.append(event)
                for group in ("retry",) if retry else SCRIPTS:
                    result = exchange(args, group, audio)
                    result.update(
                        model=model,
                        lang=lang,
                        length=length,
                        group=group,
                    )
                    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--make", action="store_true", help="Generate the recordings with Piper")
    p.add_argument("--model", default="small-role")
    p.add_argument(
        "--retry-correction",
        action="store_true",
        help="Test rephrasing a correction in the same session",
    )
    options = p.parse_args()
    os.umask(0o077)
    if options.make:
        make()
    elif options.model.startswith("small-"):
        main(options.model, options.retry_correction)
    else:
        p.error("Expected a small model")
