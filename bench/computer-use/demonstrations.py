"""Generate verified editor demonstrations and counterexamples. Never imported by the agent."""

import argparse
import base64
import json
import os
import random
from concurrent.futures import ProcessPoolExecutor

from agent import validate
from desktop import desktop
from fetch import ROOT

DATA = ROOT / "learning"
NAMES = (
    "Mette Anne Mads Emil Ole Simon Anna Bo Signe Adam Kirsten Søren Maja Katrine Lars Nora".split()
)
CITIES = "Paris Oslo København Odense Aarhus Aalborg Roskilde Vejle London Skagen Tønder Ringsted".split()


def example(index):
    rng = random.Random(index)
    name, other = rng.sample(NAMES, 2)
    city, new = rng.sample(CITIES, 2)
    first = rng.choice(["Kære", "Hej", "Dear", "Tak", "Hello", "Goddag"]) + " " + name
    line = f"{city} {rng.randint(1920, 2030)}"
    recent = rng.choice(
        [" Vi ses snart.", " It was nice.", " Tak for sidst.", " Hilsen " + other + "."]
    )
    doc = first + "\n" + line

    def write(text):
        return dict(op="type", text=text)

    choices = [
        (
            "Undo what I just dictated.",
            "Fortryd det jeg lige dikterede.",
            doc,
            recent,
            doc,
            ["ctrl+z"],
        ),
        (
            "That didn't work, remove that paragraph.",
            "Det gik ikke godt, fjern det afsnit.",
            doc,
            "\n" + recent.strip(),
            doc,
            ["ctrl+z"],
        ),
        ("Remove the last character.", "Slet det sidste tegn.", doc, "", doc[:-1], ["BackSpace"]),
        (
            "Start a new line with " + new + ".",
            "Skriv " + new + " på en ny linje.",
            doc,
            "",
            doc + "\n" + new,
            ["Return", write(new)],
        ),
        (
            "Delete the last line.",
            "Fjern den sidste linje.",
            doc,
            "",
            first,
            ["shift+Home", "BackSpace", "BackSpace"],
        ),
        (
            "Remove the first line.",
            "Slet første linje.",
            doc,
            "",
            line,
            ["ctrl+Home", "shift+Down", "Delete"],
        ),
        (
            "Put " + new + " at the top on its own line.",
            "Indsæt " + new + " på sin egen linje øverst.",
            doc,
            "",
            new + "\n" + doc,
            ["ctrl+Home", write(new + "\n")],
        ),
        ("End with a period.", "Afslut med punktum.", doc, "", doc + ".", [write(".")]),
        (
            "Replace that with " + new + ".",
            "Erstat det med " + new + ".",
            doc + " ",
            city,
            doc + " " + new,
            ["ctrl+z", write(new)],
        ),
        (
            "Change the last word to " + name + ".",
            "Ret sidste ord til " + name + ".",
            doc,
            "",
            first + "\n" + city + " " + name,
            ["ctrl+shift+Left", write(name)],
        ),
        (
            "Join the lines with a space.",
            "Saml linjerne med et mellemrum.",
            doc,
            "",
            first + " " + line,
            ["Home", "BackSpace", write(" ")],
        ),
        (
            "Delete the last word.",
            "Slet det sidste ord.",
            doc,
            "",
            first + "\n" + city + " ",
            ["ctrl+BackSpace"],
        ),
        (
            "Add a dash at the beginning.",
            "Indsæt en bindestreg i starten.",
            doc,
            "",
            "-" + doc,
            ["ctrl+Home", write("-")],
        ),
        (
            "Split before the year.",
            "Del linjen før årstallet.",
            doc,
            "",
            first + "\n" + city + "\n" + line[-4:],
            ["ctrl+Left", "BackSpace", "Return"],
        ),
        (
            "Replace the final line with " + other + ".",
            "Erstat sidste linje med " + other + ".",
            doc,
            "",
            first + "\n" + other,
            ["shift+Home", write(other)],
        ),
        (
            "Undo the last dictation.",
            "Fortryd den seneste diktering.",
            first,
            "\n" + line,
            first,
            ["ctrl+z"],
        ),
    ]
    en, da, initial, inserted, goal, actions = choices[index % len(choices)]
    danish = (index // len(choices)) % 2
    instruction = da if danish else en
    if index >= 1000:
        lead = rng.choice(
            ["", "Vil du lige ", "Kan du ", "Vær venlig at "]
            if danish
            else ["", "Please ", "Could you ", "I would like you to "]
        )
        if lead:
            instruction = lead + instruction[0].lower() + instruction[1:]
    return dict(
        instruction=instruction,
        doc=initial,
        recent=inserted,
        goal=goal,
        actions=[dict(op="key", key=a) if isinstance(a, str) else a for a in actions],
    )


def batch(indices):
    for attempt in range(3):
        try:
            return collect(indices)
        except (RuntimeError, OSError) as exc:
            print("retry", indices[0], exc, flush=True)
    return 0, len(indices)


def collect(indices):
    good = bad = 0
    rng = random.Random(indices[0])
    spec = dict(
        app="pad",
        doc="Start",
        geometry=[
            rng.randint(990, 1740),
            rng.randint(610, 930),
            rng.randint(20, 170),
            rng.randint(25, 115),
        ],
        zoom=rng.randrange(4),
    )
    with open(os.devnull, "w") as log, desktop(spec, log) as send:
        for index in indices:
            folder = DATA / f"{index:06d}"
            if (folder / "record.json").exists():
                continue
            item = example(index)
            try:
                result = send(demo={**item, "actions": [validate(a) for a in item["actions"]]})
            except RuntimeError as err:
                print("failed", index, err, flush=True)
                bad += 1
                continue
            if result["actual"] != item["goal"] or result["spoiled"] == item["goal"]:
                bad += 1
                if bad < 3:
                    print("rejected", index, item["goal"], result["actual"], flush=True)
                continue
            folder.mkdir(exist_ok=True)
            for i, image in enumerate(result["frames"]):
                (folder / f"{i}.jpg").write_bytes(base64.b64decode(image))
            item.update(
                index=index,
                geometry=spec["geometry"],
                zoom=spec["zoom"],
                negative=result["negative"],
            )
            temp = folder / "record.tmp"
            temp.write_text(json.dumps(item, ensure_ascii=False))
            temp.replace(folder / "record.json")
            good += 1
    return good, bad


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, default=1000)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    os.umask(0o077)
    DATA.mkdir(exist_ok=True, parents=True)
    with ProcessPoolExecutor(args.workers) as pool:
        batches = [list(range(i, min(args.count, i + 50))) for i in range(0, args.count, 50)]
        chunks = [
            b for b in batches if any(not (DATA / f"{i:06d}/record.json").exists() for i in b)
        ]
        for done, counts in enumerate(pool.map(batch, chunks)):
            print(done, counts, flush=True)
