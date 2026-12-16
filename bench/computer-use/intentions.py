"""Record different requests on the same document, including disturbed starting states."""

import argparse
import base64
import json
import os
import random
from concurrent.futures import ProcessPoolExecutor

from agent import validate
from demonstrations import CITIES, NAMES
from desktop import desktop
from fetch import ROOT

DATA = ROOT / "intentions"
TRAIN = 128
TOTAL = 160


def group(index):
    rng = random.Random(17000 + index)
    name = rng.choice(NAMES)
    city, other = rng.sample(CITIES, 2)
    doc = rng.choice(
        [f"Dear {name}", f"Til {name}", f"{name}, {1900 + index}", f"Noter fra {city}\n{name}"]
    )
    recent = rng.choice(["\n", " "]) + rng.choice(
        [city, f"Vi ses i {city}", f"The train to {city}", f"{name} og {city}"]
    )
    current = doc + recent
    danish = index % 2
    prefix = rng.choice(
        ["", "Øh, ", "Vent, ", "Kan du lige ", "Okay, "]
        if danish
        else ["", "Uh, ", "Wait, ", "Please ", "Could you "]
    )

    def words(en, da):
        return prefix + rng.choice((da if danish else en).split("|"))

    def write(value):
        return dict(op="type", text=value)

    def case(kind, cmd, actions, goal=current, setup=(), selected=False, question=None):
        return dict(
            kind=kind,
            instruction=cmd,
            doc=doc,
            recent=recent,
            setup=list(setup),
            actions=[dict(op="key", key=a) if isinstance(a, str) else a for a in actions],
            goal=goal,
            selection=goal if selected else "__empty_selection__",
            question=question,
        )

    undo = words(
        "remove my last dictation|undo that entire addition|scratch the part I just said|forget that paragraph",
        "fortryd det hele jeg lige sagde|slet min sidste diktering|fjern hele det nye afsnit|tag hele tilføjelsen væk",
    )
    dot = words(
        "keep it and add a full stop|end this with a period|put a dot at the end|leave those words and add a period",
        "lad det stå og sæt punktum|afslut lige med et punktum|sæt punktum til sidst|behold ordene og tilføj et punktum",
    )
    select = words(
        "select the entire document|highlight all the text|select everything in here|highlight the whole thing",
        "vælg al teksten|markér hele dokumentet|marker det hele|markér alt hvad jeg har skrevet",
    )
    replace = words(
        f"change the last word to {other}|replace the word at the end with {other}|use {other} as the last word",
        f"skift sidste ord til {other}|erstat ordet til sidst med {other}|ret det sidste ord til {other}",
    )
    trim = words(
        "remove one character at the end|drop the final letter|delete just the last character|take one letter off the end",
        "fjern et enkelt tegn til sidst|slet sidste bogstav|tag det sidste tegn væk|fjern kun det sidste bogstav",
    )
    noop = words(
        "never mind, leave it alone|no changes please|actually keep it like that|cancel that request|don't edit anything",
        "nej lad det bare stå|det skal ikke ændres|lige meget alligevel|annuller det ønske|lad være med at rette noget",
    )
    unclear = words(
        "replace this with something|move that somewhere|fix the name|change the number|send it to them",
        "flyt det et sted hen|erstat det med noget|ret navnet|skift tallet|send det til dem",
    )
    ask = "Hvad skal jeg ændre?" if danish else "What should I change?"
    yield case("undo", undo, ["ctrl+z"], doc)
    yield case("period", dot, [write(".")], current + ".")
    yield case("trim", trim, ["BackSpace"], current[:-1])
    yield case("select", select, ["ctrl+a"], selected=True)
    yield case("replace", replace, ["ctrl+shift+Left", write(other)], current[: -len(city)] + other)
    yield case("cancel", noop, [])
    yield case("unclear", unclear, [], question=ask)
    yield case(
        "question",
        words(
            "end with a question mark|add a question mark",
            "slut med spørgsmålstegn|sæt et spørgsmålstegn",
        ),
        [write("?")],
        current + "?",
    )
    yield case(
        "exclaim",
        words(
            "put an exclamation point at the end|finish with an exclamation mark",
            "tilføj et udråbstegn|slut af med udråbstegn",
        ),
        [write("!")],
        current + "!",
    )
    yield case(
        "line",
        words(f"add a new line saying {other}", f"tilføj en linje med {other}"),
        ["Return", write(other)],
        current + "\n" + other,
    )
    yield case("selection", dot, ["ctrl+End", write(".")], current + ".", ["ctrl+a"])
    yield case("already", select, [], setup=["ctrl+a"], selected=True)
    yield case("dialog", select, ["Escape", "ctrl+a"], setup=["ctrl+o"], selected=True)
    yield case("covered", dot, ["Escape", write(".")], current + ".", ["ctrl+o"])
    yield case("selected-trim", trim, ["ctrl+End", "BackSpace"], current[:-1], ["ctrl+a"])
    yield case("covered-trim", trim, ["Escape", "BackSpace"], current[:-1], ["ctrl+o"])


def collect(index):
    folder = DATA / f"{index:04}"
    rng = random.Random(index)
    spec = dict(
        app="pad",
        doc="Start",
        geometry=[
            rng.randint(1150, 1720),
            rng.randint(670, 930),
            rng.randint(18, 130),
            rng.randint(18, 100),
        ],
        zoom=2 + index % 4,
    )
    if all((folder / item["kind"] / "record.json").exists() for item in group(index)):
        return True
    with open(os.devnull, "w") as log, desktop(spec, log) as send:
        for item in group(index):
            out = folder / item["kind"]
            if (out / "record.json").exists():
                continue
            result = send(
                demo={
                    **item,
                    "check_selection": True,
                    "actions": [validate(a) for a in item["actions"]],
                }
            )
            if result["actual"] != item["goal"] or result["selection"] != item["selection"]:
                print(
                    "rejected",
                    index,
                    item["kind"],
                    result["actual"],
                    result["selection"],
                    flush=True,
                )
                return False
            out.mkdir(parents=True, exist_ok=True)
            for i, frame in enumerate(result["frames"]):
                (out / f"{i}.jpg").write_bytes(base64.b64decode(frame))
            temp = out / "record.tmp"
            temp.write_text(json.dumps(item, ensure_ascii=False))
            temp.replace(out / "record.json")
    return True


def generate(index):
    for attempt in range(3):
        try:
            if collect(index):
                return True
        except (RuntimeError, OSError) as exc:
            print("retry", index, attempt, exc, flush=True)
    return False


def records(start=0, end=TRAIN):
    for i in range(start, end):
        for item in group(i):
            folder = DATA / f"{i:04}" / item["kind"]
            record = json.loads((folder / "record.json").read_text())
            if item != record:
                raise ValueError(f"Stale recording {folder}")
            yield folder, record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--groups", type=int, default=TOTAL)
    args = parser.parse_args()
    os.umask(0o077)
    with ProcessPoolExecutor(args.workers) as pool:
        for i, ok in enumerate(pool.map(generate, range(args.groups))):
            print("group", i, ok, flush=True)
