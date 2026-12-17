"""Rich document demonstrations. Only the offline grader knows Writer structures."""

import argparse
import base64
import json
import os
import random
import subprocess as sp
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial

from desktop import desktop
from reading import decode
from workflow_collect import reader
from workflow_examples import HEADS, PEOPLE, PLACES, say, sentence, vocab
from workflow_policy import basic, locate, transcript
from workflow_sources import WORK

RICH = WORK / "writer"
NUMBERS = {
    "en": "zero one two three four five six seven eight nine".split(),
    "da": "nul en to tre fire fem seks syv otte ni".split(),
}


def label(n, lang, rng):
    return str(n) if rng.random() < 0.54 else NUMBERS[lang][n]


def rich_text(rng, lang, kind, pos, level, rows, cols, term):
    da = lang == "da"
    r, c, style = [label(n, lang, rng) for n in (rows, cols, level)]
    enloc = ["first", "second", "last"][pos]
    daloc = ["første", "anden", "sidste"][pos]
    if pos == 1 and rng.random() < 0.6:
        enloc, daloc = "middle", "midterste"
    if pos == 0 and rng.random() < 0.3:
        enloc, daloc = "top", "øverste"
    if pos == 2 and rng.random() < 0.3:
        enloc, daloc = "bottom", "nederste"
    if kind == "heading":
        return say(
            rng,
            [
                f"Make the {enloc} line heading {style}",
                f"Format the {enloc} paragraph as heading level {style}",
                f"Apply heading {style} to the {enloc} paragraph",
                f"Set the {enloc} line to a level {style} heading",
                f"Use a level {style} heading for the {enloc} line",
                f"Turn the {enloc} line into heading {style}",
                f"Give the {enloc} paragraph heading style {style}",
            ],
            [
                f"Gør {daloc} linje til overskrift {style}",
                f"Formatér den {daloc} linje som overskrift på niveau {style}",
                f"Brug overskrift {style} på {daloc} linje",
                f"Vælg overskriftsniveau {style} til {daloc} afsnit",
                f"Sæt den {daloc} linje til overskrift {style}",
                f"Lav {daloc} afsnit om til en overskrift på niveau {style}",
            ],
            lang,
        )
    if kind == "headings":
        return say(
            rng,
            [
                "Make the first paragraph heading 1 and the next one heading 2",
                "Use heading one for the title and heading two for the second line",
                "Mark the first two paragraphs as headings one and two in order",
                "Give line one a level 1 heading and line two a level 2 heading",
            ],
            [
                "Brug overskrift et på første afsnit og overskrift to på næste afsnit",
                "Lav de første to linjer til overskrift et og to",
                "Giv første linje overskrift 1 og anden linje overskrift 2",
                "Første linje skal være overskrift et og næste linje overskrift to",
            ],
            lang,
        )
    if kind == "clarify":
        return say(
            rng,
            [
                f"Create a table with {r} cells and {c} columns",
                "Insert a table, same size as last time",
                "Add a table",
                "Make this a heading",
                "Format it like before",
                f"Insert a table with {r} rows",
            ],
            [
                f"Indsæt en tabel med {r} celler og {c} kolonner",
                "Lav en tabel ligesom sidst",
                "Indsæt en tabel her",
                "Gør det til en overskrift",
                "Brug den samme formatering som før",
                f"Indsæt en tabel med {r} rækker",
            ],
            lang,
        )
    dims = rng.choice(
        [
            f"{r} rækker og {c} kolonner",
            f"{c} kolonner og {r} rækker",
            f"{r} rækker, {c} kolonner",
            f"{r} rækker med {c} kolonner",
            f"{r} rækker og {c} spalter",
        ]
        if da
        else [
            f"{r} rows and {c} columns",
            f"{c} columns and {r} rows",
            f"{r} rows, {c} columns",
            f"{r} rows by {c} columns",
            f"{r} rows with {c} columns",
        ]
    )
    if kind == "table":
        return say(
            rng,
            [
                f"Insert a table with {dims}",
                f"Add a blank table here with {dims}",
                f"Create a table on this empty line, {dims}",
                f"I want a table with {dims} underneath",
                f"Make a table below that with {dims}",
                f"Put in a table, {dims}",
                f"Give me a table here with {dims}",
            ],
            [
                f"Lav en tabel med {dims}",
                f"Indsæt en tom tabel med {dims}",
                f"Sæt en tabel ind her med {dims}",
                f"Opret en tabel nedenunder med {dims}",
                f"Jeg skal bruge en tabel med {dims}",
                f"Lav en tabel på den tomme linje, {dims}",
            ],
            lang,
        )
    if kind == "structure":
        return say(
            rng,
            [
                f"Split the last paragraph after {term}. Then make the top line a heading and insert a table below the heading with {dims}",
                f"Break the second paragraph up after {term}, make the first line heading one and put a table below it with {dims}",
                f"Separate the last two words into paragraphs. Use a heading for the title and add a table under it with {dims}",
                f"Split after {term}. Turn the line above into a heading. Under that insert a table with {dims}",
            ],
            [
                f"Del det sidste afsnit efter {term}. Gør første linje til en overskrift og indsæt en tabel med {dims} nedenunder",
                f"Del anden linje efter {term}, lav en overskrift af titlen og sæt en tabel under titlen med {dims}",
                f"Del de to sidste ord i hvert sit afsnit. Lav den øverste linje til en overskrift og tilføj en tabel nedenunder med {dims}",
                f"Del efter {term}. Lav linjen ovenover til en overskrift. Indsæt en tabel med {dims} under den",
            ],
            lang,
        )
    raise ValueError(kind)


def example(index, dev=False):
    rng = random.Random((29800491 if dev else 222198) + index)
    title = rng.choice(HEADS)[index % 2]
    first, second, third = vocab(rng, PLACES if index % 3 else PEOPLE, 3)
    level = rng.choice([1, 2])
    pos = rng.randrange(3)
    kind = [
        "heading",
        "table",
        "structure",
        "headings",
        "table",
        "heading",
        "structure",
        "clarify",
        "heading",
        "table",
    ][index % 10]
    rows, cols = rng.randint(2, 7), rng.randint(2, 6)
    if kind == "clarify" and rows % cols == 0:
        rows, cols = 3, 5
    lines = [title, f"{first} {second}", sentence(rng, index % 2)]
    goal = [[t, 0] for t in lines]
    steps = []
    if kind == "heading":
        steps = ["ctrl+Home"] + ["Down"] * pos + [f"ctrl+{level}"]
        goal[pos][1] = level
    elif kind == "headings":
        steps = ["ctrl+Home", "ctrl+1", "Down", "ctrl+2"]
        goal[0][1] = 1
        goal[1][1] = 2
    elif kind in ("structure", "table"):
        table = ["table", rows, cols]
        if kind == "structure":
            lines = lines[:2]
            steps = [
                "ctrl+Home",
                "ctrl+1",
                "Down",
                "Home",
                "ctrl+Right",
                "BackSpace",
                "Return",
                "ctrl+Home",
                "Down",
                "Home",
            ]
            goal = [[title, 1], table, [first, 0], [second, 0]]
        else:
            lines = [title, ""]
            goal = [[title, 0], table, ["", 0]]
        steps += ["ctrl+F12", "Tab", "ctrl+a", str(cols), "Tab", "ctrl+a", str(rows), "Return"]
    else:
        steps = ["?"]
    requests = [
        rich_text(rng, lang, kind, pos, level, rows, cols, first)
        for lang in ("en", "da", "en", "da")
    ]
    if dev:
        if kind == "table":
            requests = [
                f"Could you put a {rows} row table here with {cols} columns?",
                f"Sæt en tabel med {cols} kolonner og {rows} rækker ind på den blanke linje.",
            ]
        if kind == "structure":
            requests = [
                f"Split after {first}, make a heading out of the title, then insert a table beneath it with {rows} rows and {cols} columns.",
                f"Del efter {first}, brug titlen som overskrift, indsæt så en tabel nedenunder med {rows} rækker og {cols} kolonner.",
            ]
    spec = dict(
        app="writer",
        doc="\n".join(lines),
        recent="",
        geometry=[
            rng.randint(1420, 1750),
            rng.randint(810, 950),
            rng.randint(20, 120),
            rng.randint(20, 95),
        ],
    )
    return spec, dict(
        group=kind, requests=list(dict.fromkeys(requests)), steps=steps, expected=goal
    )


def record(index, sections=False):
    if sections:
        from workflow_recent import page_reader
        from workflow_sections import section
    folder = (WORK / "sections" if sections else RICH) / f"{index:05}"
    path = folder / "record.json"
    if path.exists():
        return json.loads(path.read_text())["group"]
    spec, item = (section if sections else example)(index)
    with desktop(spec, sp.DEVNULL) as send:
        first = send(width=1920)
        image = decode(first)
        words = (page_reader() if sections else reader())(image)
        before = transcript(words)
        modal = None
        for step in item["steps"]:
            if step == "?":
                break
            if step.startswith("@"):
                try:
                    action, _ = locate(step, words, image.size)
                except ValueError:
                    item = dict(
                        group="unclear",
                        tasks=[dict(t, steps=["?"]) for t in item["tasks"]],
                        expected=[[s, 0] for s in spec["doc"].splitlines()],
                    )
                    break
                send(action=action)
                time.sleep(0.1)
            else:
                send(action=basic(step))
            time.sleep(0.34 if step == "ctrl+F12" else 0.15 if step == "Return" else 0.046)
            if step == "ctrl+F12":
                modal = send(width=960)
        time.sleep(0.28)
        last = send(width=960)
        actual = send(observe="writer")
        if actual != item["expected"]:
            return "rejected-" + item["group"]
    folder.mkdir(parents=True, exist_ok=True)
    for file, frame in [("screen", first), ("modal", modal), ("after", last)]:
        if frame:
            (folder / f"{file}.jpg").write_bytes(base64.b64decode(frame["image"]))
    tmp = folder / "record.tmp"
    tmp.write_text(json.dumps(dict(**item, screen=before), ensure_ascii=False))
    tmp.replace(path)
    return item["group"]


def collect(index, sections=False):
    for attempt in range(3):
        try:
            return record(index, sections)
        except (RuntimeError, OSError, sp.SubprocessError) as err:
            print("retry", index, str(err)[:80], flush=True)
    return "failed"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sections", action="store_true")
    p.add_argument("--count", type=int, required=True)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    os.umask(0o077)
    counts = Counter()
    with ProcessPoolExecutor(args.workers) as pool:
        for i, k in enumerate(
            pool.map(partial(collect, sections=args.sections), range(args.count))
        ):
            counts[k] += 1
            if i < 10 or i % 20 == 0 or i + 1 == args.count:
                print(i + 1, dict(counts), flush=True)
