"""Generate combined edits across multiple sections for Writer demonstrations."""

import random

from workflow_examples import HEADS, PEOPLE, PLACES, say, sentence, vocab
from workflow_writer import label


def request(rng, lang, rows, cols, anchor, ambiguous):
    da = lang == "da"
    r, c = label(rows, lang, rng), label(cols, lang, rng)
    height = (
        r + (" celler" if ambiguous else " rækker")
        if da
        else r + (" cells" if ambiguous else " rows")
    )
    width = c + (" kolonner" if da else " columns")
    dims = rng.choice(
        [height + (" og " if da else " and ") + width, width + (" og " if da else " and ") + height]
    )
    a = rng.choice(
        [
            "Divide the last paragraph into two",
            "In the last section split up the paragraph",
            "Split the final paragraph between the sentences",
            "Put the last two sentences in separate paragraphs",
            f"Split the last paragraph after {anchor}",
            f"Start a new paragraph after {anchor} at the bottom",
        ]
    )
    b = rng.choice(
        [
            "turn the line above into a heading",
            "make the preceding line a level one heading",
            "use the line above as a header",
            "make a heading from the line before it",
        ]
    )
    d = rng.choice(
        [
            "Del det sidste afsnit i to",
            "Del det nederste afsnit mellem sætningerne",
            "I sidste sektion skal du dele afsnittet op",
            "Sæt de to sidste sætninger i hver sit afsnit",
            f"Del sidste afsnit efter {anchor}",
        ]
    )
    e = rng.choice(
        [
            "gør linjen ovenover til en overskrift",
            "brug linjen før som overskrift",
            "lav en overskrift af linjen ovenfor",
        ]
    )
    return say(
        rng,
        [
            f"{a}, {b} and insert a table underneath the heading with {dims}",
            f"{a}. Then {b} and put a table below it with {dims}",
            f"{a}, {b}, then add a table with {dims} just below that heading",
        ],
        [
            f"{d}, {e} og indsæt en tabel med {dims} under overskriften",
            f"{d}. Så skal du {e} og lave en tabel med {dims} lige under den",
            f"{d}, {e} og tilføj en tabel nedenunder med {dims}",
        ],
        lang,
    )


def section(index, dev=False):
    rng = random.Random((51970238 if dev else 9012356) + index)
    da = rng.randrange(2)
    headings = [h[da] for h in rng.sample(HEADS, 4)]
    lines = []
    for h in headings[: rng.randint(1, 3)]:
        lines.extend([h, sentence(rng, da)])
    places = [w for w in dict.fromkeys(PLACES) if w not in " ".join(lines)]
    a, b = vocab(rng, places, 2)
    who = rng.choice(PEOPLE)
    if da:
        first = rng.choice(
            [
                f"Vi tog til {a}.",
                f"{who} kom fra {a}.",
                f"Vi mødtes i {a}.",
                f"Første stop var {a}.",
                f"Vi startede i {a}.",
            ]
        )
        second = rng.choice(
            [
                f"Næste stop var {b}.",
                f"Vi fortsatte til {b}.",
                "Toget var forsinket.",
                "Det gik meget godt.",
                "Alle deltog i mødet.",
            ]
        )
    else:
        first = rng.choice(
            [
                f"We went to {a}.",
                f"{who} came from {a}.",
                f"Our team met in {a}.",
                f"We first visited {a}.",
                f"The trip began in {a}.",
            ]
        )
        second = rng.choice(
            [
                f"Next we saw {b}.",
                f"Others stayed in {b}.",
                "The train was late.",
                "Everyone took notes.",
                "It was a productive day.",
            ]
        )
    title = headings[-1]
    initial = [*lines, title, first + " " + second]
    rows, cols = rng.randint(2, 7), rng.randint(2, 6)
    steps = [
        f"@0 {a}",
        "Right",
        "Delete",
        "Return",
        "Up",
        "Up",
        "Home",
        "ctrl+1",
        "Down",
        "Home",
        "ctrl+F12",
        "Tab",
        "ctrl+a",
        str(cols),
        "Tab",
        "ctrl+a",
        str(rows),
        "Return",
    ]
    expected = [[s, 0] for s in lines] + [
        [title, 1],
        ["table", rows, cols],
        [first, 0],
        [second, 0],
    ]
    tasks = []
    for language in ("en", "da"):
        for i in range(5):
            ambiguous = i == 4
            tasks.append(
                dict(
                    group="clarify" if ambiguous else "section",
                    request=request(rng, language, rows, cols, a, ambiguous),
                    steps=["?"] if ambiguous else steps,
                )
            )
    if dev:
        for i, t in enumerate(tasks):
            r = "cells" if i == 4 else "rows"
            s = "celler" if i == 9 else "rækker"
            t["request"] = (
                f"In the final section, break up the paragraph. Turn the line above that into a header and make a table just below it with {rows} {r} and {cols} columns."
                if i < 5
                else f"Del afsnittet i sidste del af teksten i to, gør linjen ovenover til overskrift og lav en tabel lige under den med {rows} {s} og {cols} kolonner."
            )
    spec = dict(
        app="writer",
        doc="\n".join(initial),
        recent="",
        geometry=[
            rng.randint(1420, 1750),
            rng.randint(810, 950),
            rng.randint(20, 120),
            rng.randint(20, 95),
        ],
    )
    return spec, dict(group="section", tasks=tasks, steps=steps, expected=expected)
