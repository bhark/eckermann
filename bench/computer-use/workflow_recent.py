"""Generate and physically check corrections with competing intents after a dictation paste."""

import argparse
import base64
import json
import os
import random
import re
import subprocess as sp
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial

from desktop import desktop
from reading import decode
from workflow_collect import actions, reader
from workflow_examples import (
    HEADS,
    PEOPLE,
    PLACES,
    mark,
    say,
    sentence,
    task,
    vocab,
    wording,
)
from workflow_policy import transcript
from workflow_sources import WORK

RECENT = WORK / "recent"


def context(index, dev=False):
    rng = random.Random((9022017 if dev else 8153216) + index)
    da = index % 2
    who = rng.choice(PEOPLE)
    city, new = vocab(rng, PLACES, 2)
    title = rng.choice(HEADS)[da]
    doc = rng.choice(
        [
            title,
            title + "\n" + sentence(rng, da),
            sentence(rng, da),
            title + "\n\n" + sentence(rng, da) + "\n" + sentence(rng, da),
        ]
    )
    en = [
        f"Call {who}",
        f"Please pack for {city}",
        f"I will be in {city}",
        f"We can always ask {who}",
        f"Send the plans to {who}",
        f"I saw {who} in {city}",
        f"Meet at the station in {city}",
        f"Tomorrow we leave for {city}",
        f"Dear {who}",
        f"Our new editor is {who}",
    ]
    dk = [
        f"Ring til {who}",
        f"Vi kører til {city}",
        f"Giv besked til {who}",
        f"Så spørger vi {who}",
        f"Jeg er på vej til {city}",
        f"Husk at skrive til {who}",
        f"Jeg mødte {who} i {city}",
        f"Vi får besøg fra {city}",
        f"Hej {who}",
        f"Venlig hilsen {who}",
    ]
    phrase = rng.choice(dk if da else en)
    recent = rng.choice([" ", "\n", "\n\n"]) + phrase
    setup = rng.choice([[], [], [], [], ["ctrl+Home"]])
    spec = dict(
        app="pad",
        collect_words=True,
        doc=doc,
        recent=recent,
        setup=setup,
        zoom=rng.randint(1, 4),
        geometry=[
            rng.randint(1430, 1720),
            rng.randint(790, 945),
            rng.randint(5, 150),
            rng.randint(8, 108),
        ],
    )
    return spec, new


def requests(spec, new, index):
    rng = random.Random(85662 + index)
    voice = rng.choice(["da", "en"])
    doc, recent = spec["doc"], spec["recent"]
    text = doc + recent
    phrase = recent.strip()
    word = phrase.split()[-1]
    remove = [
        "Undo what I just dictated",
        "Take that last bit back",
        "No, remove what I just said",
        "Get rid of the last thing I dictated",
        "That came out wrong, can you undo it",
        "Forget that last paragraph",
        "Delete my latest dictation",
        "Remove the text I just dictated, keep everything else",
        "Undo that",
        "No, go back one step",
        "That didn't sound right. Delete it please",
        "Take out the passage I just added",
        "Delete the last paragraph I dictated",
        "Actually I don't want that after all",
        "Just undo my last addition",
        "Roll back the last dictation",
        "I regret writing that, remove it again",
        "Scratch that",
        "Forget the bit I just added",
        "Undo the last paste",
    ]
    fjern = [
        "Fjern lige det jeg lige dikterede",
        "Slet det jeg lige har sagt",
        "Nej det duer ikke, fortryd",
        "Tag den sidste diktering væk",
        "Jeg fortryder det sidste afsnit",
        "Slet det jeg lige skrev men behold resten",
        "Det gik ikke så godt, fjern det lige igen",
        "Fortryd min seneste diktering",
        "Fortryd det der",
        "Gå et trin tilbage",
        "Drop det sidste jeg sagde",
        "Det kom forkert ud. Slet det igen",
        "Fjern teksten jeg lige tilføjede",
        "Lad os fjerne det sidste afsnit jeg dikterede",
        "Jeg vil alligevel ikke have det sidste med",
        "Slet lige min sidste tilføjelse",
        "Rul den sidste diktering tilbage",
        "Jeg fortryder at jeg skrev det. Fjern det igen",
        "Slet det sidste jeg lige har tilføjet",
        "Fortryd indsættelsen",
    ]
    for lang in ["en", "da"]:
        yield task("undo", say(rng, remove, fjern, lang), ["ctrl+z"], doc)
    req = say(
        rng,
        [
            "Add a full stop to the end",
            "End the last sentence with a period",
            "Keep everything and add a period",
            "Finish that off with a full stop",
            "Put a period after the dictation",
            "Just add a dot at the end of the document",
            "Put a full stop after what I said",
            "Keep what I wrote and end it with a period",
        ],
        [
            "Sæt punktum til sidst",
            "Afslut lige med et punktum",
            "Behold teksten og sæt punktum",
            "Tilføj et punktum efter den sidste sætning",
            "Sæt et punktum efter dikteringen",
            "Sæt punktum efter det jeg lige sagde",
            "Behold det jeg skrev og afslut med et punktum",
            "Der mangler et punktum til sidst",
        ],
        voice,
    )
    yield task("period", req, ["ctrl+End", "period"], text + ".")
    req = say(
        rng,
        [
            "Select the whole document",
            "Highlight all the text here",
            "Mark everything",
            "Select everything in this editor",
            "Select all",
            "Highlight all of it",
        ],
        [
            "Markér det hele",
            "Vælg hele dokumentet",
            "Markér alt",
            "Vælg al teksten i dokumentet",
            "Markér hele teksten",
            "Markér alt i editoren",
        ],
        voice,
    )
    yield task("all", req, ["ctrl+a"], text, text)
    if text.casefold().count(phrase.casefold()) == 1:
        req = say(
            rng,
            [
                "Select the words I just dictated",
                "Highlight my last dictation",
                "Select everything I just said",
                "Select only the new text",
                "Mark my latest dictation",
                "Highlight what I just dictated without changing it",
            ],
            [
                "Markér kun det jeg lige dikterede",
                "Vælg teksten jeg lige sagde",
                "Markér hele min sidste diktering",
                "Vælg kun den nye tekst",
                "Markér det jeg lige har sagt uden at ændre det",
            ],
            voice,
        )
        yield task("recent selection", req, ["@0 " + phrase], text, phrase)
    if len(re.findall(r"\b" + word + r"\b", text, re.I)) == 1:
        req = say(
            rng,
            [
                f"Replace the last word with {new}",
                f"Make the final word {new}",
                f"Change the last word I dictated to {new}",
                f"The last word ought to be {new}",
                f"Substitute {new} for the last word",
                f"Correct the last word to {new}, please",
            ],
            [
                f"Ret sidste ord til {new}",
                f"Skift det sidste ord ud med {new}",
                f"Det sidste ord jeg sagde skal være {new}",
                f"Det sidste ord skulle have været {new}",
                f"Erstat det sidste ord i min diktering med {new}",
                f"Lav sidste ord om til {new}",
            ],
            voice,
        )
        expected = text[: -len(word)] + new
        yield task("last word", req, ["@0 " + word, "=" + new], expected)
        yield task(
            "named word", wording(rng, voice, word, new), ["@0 " + word, "=" + new], expected
        )
        yield task("named selection", mark(rng, voice, word), ["@0 " + word], text, word)
    yield task(
        "cancel",
        rng.choice(
            [
                "Never mind",
                "Please leave that as it is",
                "Cancel. Don't change anything.",
                "Just leave it alone",
                "No, forget the command",
                "Stop, lad teksten være",
                "Vent, fortryd ikke alligevel",
                "Lad det stå som det er",
                "Lad være med at gøre noget",
                "Nej, annullér kommandoen",
            ]
        ),
        ["."],
        text,
    )
    yield task(
        "ask",
        rng.choice(
            [
                "Change that",
                "Fix it",
                "Put in the correct word",
                "Replace the last word",
                "Can you make it right?",
                "Ret det lige",
                "Erstat det sidste ord",
                "Indsæt det rigtige ord",
                "Kan du ændre det?",
            ]
        ),
        ["?"],
        text,
    )


@lru_cache(maxsize=1)
def page_reader():
    from workflow_read import PageReader

    return PageReader()


def record(index, dictated=False):
    folder = (WORK / "dictated" if dictated else RECENT) / f"{index:05}"
    path = folder / "record.json"
    if path.exists():
        return Counter(i["group"] for i in json.loads(path.read_text())["tasks"])
    if dictated:
        from workflow_dictated import examples, utterance

        spec, lang = utterance(index, context)
        tasks = examples(spec, lang, index, requests)
    else:
        spec, new = context(index)
        tasks = requests(spec, new, index)
    accepted = []
    with desktop(spec, sp.DEVNULL) as send:
        frame = send(width=1920)
        image = decode(frame)
        words = (page_reader() if dictated else reader())(image)
        for t in tasks:
            try:
                moves = list(actions(t["steps"], words, image.size))
            except ValueError:
                continue
            if moves:
                result = send(
                    example_trace=dict(
                        doc=spec["doc"], recent=spec["recent"], setup=spec["setup"], actions=moves
                    )
                )
                if result != {"selection": t["selection"], "doc": t["expected"]}:
                    continue
            accepted.append(dict(request=t["request"], group=t["group"], steps=t["steps"]))
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "screen.jpg").write_bytes(base64.b64decode(frame["image"]))
    temp = folder / "record.tmp"
    temp.write_text(
        json.dumps(
            dict(
                index=index,
                recent=spec["recent"],
                source=spec.get("source"),
                screen=transcript(words),
                tasks=accepted,
            ),
            ensure_ascii=False,
        )
    )
    temp.replace(path)
    return Counter(i["group"] for i in accepted)


def collect(index, dictated=False):
    for i in range(3):
        try:
            return record(index, dictated)
        except (RuntimeError, OSError, sp.SubprocessError) as err:
            print("retry", i, index, str(err)[:80], flush=True)
    raise RuntimeError(f"failed to collect recent example {index}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, required=True)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--dictated", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    counts = Counter()
    with ProcessPoolExecutor(args.workers) as pool:
        for i, c in enumerate(
            pool.map(partial(collect, dictated=args.dictated), range(args.count))
        ):
            counts.update(c)
            if i < 5 or i % 20 == 0 or i + 1 == args.count:
                print(i + 1, counts.total(), dict(counts), flush=True)
