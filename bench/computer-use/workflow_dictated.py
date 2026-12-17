"""Longer dictations from disjoint English and Danish training transcripts."""

import random
import re
from functools import lru_cache

from workflow_examples import mark, say, task, wording
from workflow_sources import FILES, SOURCES, verify


@lru_cache(maxsize=2)
def sentences(lang):
    data = {}
    for prefix in ("fleurs-", "fleurs-train-"):
        path = SOURCES / (prefix + lang + ".tsv")
        verify(path, *FILES[path.name][-2:])
        lines = [s.split("\t") for s in path.read_text().splitlines()]
        if prefix == "fleurs-":
            held = {r[0] for r in lines}
            texts = {r[2].casefold() for r in lines}
        else:
            for key, _, text, *_ in lines:
                if key in held or text.casefold() in texts:
                    continue
                if re.fullmatch(r"[\w.,’' -]{44,220}[.?!]", text):
                    data[key] = text
    return list(data.items())


def utterance(index, context):
    rng = random.Random(631185 + index)
    lang = "da" if index % 2 else "en"
    key, text = sentences(lang)[index // 2]
    spec, _ = context(index)
    spec["recent"] = rng.choice(["\n", "\n\n", " "]) + text
    spec["source"] = ["FLEURS", key]
    spec["app"] = rng.choice(["pad", "pad", "geany"])
    spec["zoom"] = rng.choice([1, 1, 2, 2, 3])
    return spec, lang


def examples(spec, lang, index, requests):
    rng = random.Random(831342 + index)
    doc = spec["doc"]
    recent = spec["recent"]
    text = doc + recent
    for t in requests(spec, "placeholder", index):
        if t["group"] in ("undo", "all", "ask", "cancel"):
            yield t

    req = say(
        rng,
        [
            "That wasn't right. Please remove the last bit",
            "Let's take out the paragraph I dictated a moment ago",
            "That came out funny. Get rid of it please",
            "Reverse the dictation I just added",
            "Actually undo the new paragraph",
            "Back up one dictation, please",
            "Could we lose what I just added",
            "No thanks, I want my last dictation gone",
            "Take me back to the text before that last paste",
            "That whole new paragraph should go",
        ],
        [
            "Det var forkert. Fjern lige det sidste jeg sagde",
            "Tag lige det afsnit ud som jeg dikterede før",
            "Det blev lidt mærkeligt, kan du fjerne det igen",
            "Gå tilbage til teksten før min diktering",
            "Fortryd lige det nye afsnit",
            "Tag den sidste tilføjelse tilbage tak",
            "Kan vi fjerne det jeg netop har skrevet",
            "Nej tak, min sidste diktering skal ud",
            "Jeg vil tilbage til før den sidste indsættelse",
            "Hele det nye afsnit skal væk",
        ],
        lang,
    )
    yield task("undo", req, ["ctrl+z"], doc)
    options = (
        "market school desk drawing train envelope plant message concert floor radio paper address letter apple beach street village camera lamp ticket garden"
        if lang == "en"
        else "marked skole bord tegning tog brev plante besked koncert gulv radio papir adresse møde frugt strand vej landsby kamera lampe billet have"
    ).split()
    rng.shuffle(options)
    tokens = list(re.finditer(r"\b[^\W\d_]+\b", recent))
    if not tokens:
        return
    candidates = [
        m
        for m in tokens
        if len(m[0]) >= 4
        and len(re.findall(r"(?<!\w)" + re.escape(m[0]) + r"(?!\w)", text, re.I)) == 1
    ]
    rng.shuffle(candidates)
    for m in candidates[:2]:
        source = m[0]
        new = options.pop()
        expected = doc + recent[: m.start()] + new + recent[m.end() :]
        yield task(
            "named word", wording(rng, lang, source, new), ["@0 " + source, "=" + new], expected
        )
        yield task("named selection", mark(rng, lang, source), ["@0 " + source], text, source)
    last = tokens[-1]
    if last not in candidates:
        return
    new = options.pop()
    expected = doc + recent[: last.start()] + new + recent[last.end() :]
    for _ in range(2):
        req = say(
            rng,
            [
                f"Make the last word {new}",
                f"Replace the word at the end with {new}",
                f"I want {new} in place of the last word",
                f"Correct the last word I said to {new}",
                f"Use {new} at the very end instead of the current word",
                f"Set the final word to {new}",
                f"The last word was meant to be {new}",
            ],
            [
                f"Ret det sidste ord i teksten til {new}",
                f"Skift det allersidste ord ud med {new}",
                f"Det skal være {new} i stedet for det sidste ord",
                f"Det sidste ord jeg sagde var {new}",
                f"Brug {new} i stedet for ordet til sidst",
                f"Erstat sidste ord med {new}",
                f"Sidste ord skulle være {new}",
            ],
            lang,
        )
        yield task("last word", req, ["@0 " + last[0], "=" + new], expected)
