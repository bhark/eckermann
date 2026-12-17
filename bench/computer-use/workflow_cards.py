"""Build visual exercises from verified edits in fresh lab windows on Linux."""

import json
from contextlib import closing

from workflow_bench import SAMPLES


def cases():
    pad, geany, writer = SAMPLES
    notes = pad[1]
    train = geany[1] + geany[2]
    title, intro, subtitle, text = writer[1].splitlines()
    grid = ["ctrl+F12", "Tab", "ctrl+a", "4", "Tab", "ctrl+a", "3", "Return"]
    paras = [[line, 0] for line in writer[1].splitlines()]

    def card(name, scene, plan, goal, selection=None):
        app, doc, recent, _ = scene
        if app != "writer":
            goal = dict(doc=goal, selection=selection or "__empty_selection__")
        return name, dict(app=app, doc=doc, recent=recent), plan, goal

    yield card("destination", pad, ["@0 Oslo", "=Berlin"], notes.replace("Oslo", "Berlin"))
    yield card("highlight", pad, ["@0 Rome"], notes, "Rome")
    yield card("station", geany, ["@0 Kolding", "=Odense"], train.replace("Kolding", "Odense"))
    yield card("last-paste", geany, ["ctrl+z"], geany[1])
    yield card("title", writer, ["ctrl+Home", "ctrl+1"], [[title, 1], *paras[1:]])
    yield card("whole", geany, ["ctrl+a"], train, train)
    yield card(
        "phrase", pad, ["@0 The flight", "=The train"], notes.replace("The flight", "The train")
    )
    yield card("weekday", geany, ["@0 torsdag", "=fredag"], train.replace("torsdag", "fredag"))
    yield card(
        "itinerary",
        pad,
        ["@0 Oslo", "=Paris", "@0 Rome", "=London"],
        notes.replace("Oslo", "Paris").replace("Rome", "London"),
    )
    yield card(
        "two-headings",
        writer,
        ["ctrl+Home", "ctrl+1", "Down", "ctrl+2"],
        [[title, 1], [intro, 2], *paras[2:]],
    )
    yield card(
        "grid", ("writer", title + "\n", "", []), grid, [[title, 0], ["table", 3, 4], ["", 0]]
    )
    first, second = text.split(". ")
    yield card(
        "section",
        writer,
        [
            "@0 Madrid",
            "Right",
            "Delete",
            "Return",
            "Up",
            "Up",
            "Home",
            "ctrl+1",
            "Down",
            "Home",
            *grid,
        ],
        [*paras[:2], [subtitle, 1], ["table", 3, 4], [first + ".", 0], [second, 0]],
    )


def build(folder):
    """Only these built-in fixtures may dispatch input. Never read a participant's answers."""
    from reading import decode
    from workflow_control import run
    from workflow_engine import editor
    from workflow_read import PageReader

    folder.mkdir()
    with closing(PageReader()) as reader:
        for name, spec, plan, expected in cases():
            with editor(spec) as send:
                before = send(width=1920)
                image = decode(before)
                words = reader(image)
                # The text here only supplies literal grounding for the input checks.
                context = " ".join(
                    s[3:] if s.startswith("@") else s[1:] for s in plan if s.startswith(("@", "="))
                )
                if any(step.startswith("=") for step in plan):
                    context = "Replace " + context
                if "ctrl+F12" in plan:
                    context += " 3 rows 4 columns"
                row = dict(events=[])
                result = run(
                    send,
                    None,
                    context or "fixture",
                    spec["recent"],
                    row,
                    reader=reader,
                    planner=lambda *_: plan,
                )
                after = decode(send(width=1920))
                actual = send(observe=spec["app"])
                if result != "done" or actual != expected:
                    raise RuntimeError(
                        f"Unverified exercise {name}: {result} {row.get('reason', '')} {actual!r}"
                    )
            corner = min(w.box[0] for w in words) - 15, min(w.box[1] for w in words) - 12
            x, y = corner
            width, height = (774, 222) if spec["app"] == "writer" else (395, 88)
            for label, frame in (("before", image), ("after", after)):
                frame.crop((x, y, x + width, y + height)).save(folder / f"{name}-{label}.png")
            (folder / f"{name}.json").write_text(json.dumps([vars(w) for w in words]))
