"""Generate complementary multi-application training trajectories, isolated from inference."""

import base64
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

from agent import validate
from demonstrations import CITIES, NAMES
from desktop import desktop
from fetch import ROOT


def task(i):
    kind = i % 8
    name = NAMES[(i // 8) % len(NAMES)]
    city = CITIES[(i // 8) % len(CITIES)]
    level = 1 + (i // 8) % 2
    doc = f"{name}\n{city}\n{i}"
    normal = [[s, 0] for s in doc.splitlines()]
    write = dict(op="type", text=name)
    if kind == 0:
        normal[0][1] = level
        return (
            "writer",
            doc,
            f"Give the first paragraph heading style {level}.",
            f"Giv første afsnit overskriftstypen {level}.",
            ["ctrl+Home", f"ctrl+{level}"],
            normal,
        )
    if kind == 1:
        normal[-1][1] = level
        return (
            "writer",
            doc,
            f"Set the bottom paragraph to heading {level}.",
            f"Brug overskrift {level} på det nederste afsnit.",
            [f"ctrl+{level}"],
            normal,
        )
    if kind == 2:
        normal[0][1] = 1
        normal[1][1] = 2
        return (
            "writer",
            doc,
            "Turn the top two paragraphs into headings one and two.",
            "Gør de to første afsnit til overskrift et og to.",
            ["ctrl+Home", "ctrl+1", "Down", "ctrl+2"],
            normal,
        )
    if kind == 3:
        return (
            "writer",
            name + "\n",
            "Insert a two by two table here.",
            "Lav her en tabel på to gange to.",
            ["ctrl+F12", "Return"],
            [[name, 0], ["table", 2, 2], ["", 0]],
        )
    if kind == 4:
        files = {f + ".txt": f + ".txt" for f in ("Draft", "Report", "Notes")}
        return (
            "files",
            "",
            f"Create a directory called {name}.",
            f"Opret en mappe med navnet {name}.",
            ["ctrl+shift+n", write, "Return"],
            {**files, name: None},
        )
    if kind == 5:
        return (
            "web",
            "",
            "Subscribe to Weekly news.",
            "Tilmeld dig Weekly news.",
            ["Tab", "Tab", "space"],
            ["", True, "Odense", False, False],
        )
    if kind == 6:
        return (
            "web",
            "",
            f"Put {name} in the first box and save.",
            f"Skriv {name} i første felt og gem.",
            ["Tab", write, "Tab", "Tab", "Tab", "Return"],
            [name, False, "Odense", True, False],
        )
    return (
        "web",
        "",
        "Press Save.",
        "Tryk på Save.",
        ["Tab", "Tab", "Tab", "Tab", "Return"],
        ["", False, "Odense", True, False],
    )


def generate(i):
    folder = ROOT / "applications" / f"{i:05d}"
    if (folder / "record.json").exists():
        return True
    app, doc, en, da, actions, goal = task(i)
    spec = dict(
        app=app, doc=doc, recent="", geometry=[1430 + i % 13 * 16, 830, 45 + i % 12 * 5, 50]
    )
    steps = [dict(op="key", key=a) if isinstance(a, str) else a for a in actions]
    with open(os.devnull, "w") as log, desktop(spec, log) as send:
        frames = [send(width=960)]
        for action in steps:
            send(action=validate(action))
            time.sleep(0.42 if app != "web" else 0.13)
            frames.append(send(width=960))
        try:
            actual = send(observe=app)
        except RuntimeError as err:
            print("Observation failed", i, err, flush=True)
            return False
    if actual != goal:
        print("Rejected", i, actual, flush=True)
        return False
    folder.mkdir(exist_ok=True, parents=True)
    for j, frame in enumerate(frames):
        (folder / f"{j}.jpg").write_bytes(base64.b64decode(frame["image"]))
    (folder / "record.json").write_text(
        json.dumps(dict(**spec, instruction=en, da=da, actions=steps, goal=goal))
    )
    return True


if __name__ == "__main__":
    os.umask(0o077)
    with ProcessPoolExecutor(4) as pool:
        print("Accepted", sum(pool.map(generate, range(128))))
