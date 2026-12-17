"""Alternate ways to describe the same verified edit, including nearby no-input requests."""

import random

from workflow_examples import DANSK, PEOPLE, PLACES, WORDS, mark, say


def correction(rng, lang, old, new):
    return say(
        rng,
        [
            f"I got {old} wrong. That needs to read {new}",
            f"{old} is a mistake. Please put {new} there",
            f"That was supposed to say {new} rather than {old}",
            f"I typed {old} by mistake, I was trying to write {new}",
            f"I said {old} earlier, I meant {new}",
            f"Can we have {new} where it currently says {old}",
            f"In place of {old} I'd like {new}",
            f"{old} needs changing to {new}",
            f"{new} is what I meant by {old}",
            f"My mistake, {new} should go where {old} is",
            f"That's {new} where you've got {old}",
            f"Instead of writing {old}, write {new}",
            f"Please correct the word {old}. It ought to be {new}",
            f"The bit that says {old} should be {new}",
            f"Get rid of {old} and put {new} there instead",
            f"Edit this, {new} instead of {old} please",
        ],
        [
            f"Der er en fejl i {old}. Skriv {new} der",
            f"Jeg sagde {old} før men jeg mente faktisk {new}",
            f"Det skulle have været {new} og ikke {old}",
            f"Jeg fik skrevet {old} ved en fejl, ret det til {new}",
            f"Der hvor jeg sagde {old} skal det være {new}",
            f"Kan du sætte {new} ind der hvor der nu står {old}",
            f"I stedet for {old} vil jeg have {new}",
            f"{old} skal ændres til {new}",
            f"Der skulle stå {new} i stedet for {old}",
            f"Jeg tog fejl, {new} skal stå på pladsen for {old}",
            f"Det hedder {new} der hvor du har skrevet {old}",
            f"Skriv ikke {old}, skriv {new}",
            f"Ret venligst ordet {old}. Det skal hedde {new}",
            f"Det sted hvor der står {old} skal der stå {new}",
            f"Tag {old} ud og sæt {new} ind i stedet",
            f"Det skal rettes, skriv {new} i stedet for {old} tak",
        ],
        lang,
    )


def unclear(rng, lang, target):
    vague = rng.choice(
        [
            "a better expression",
            "the right word",
            "a different one",
            "the same as before",
            "something more polite",
            "another word",
            "the opposite",
            "a shorter version",
            "whatever you think",
            "the actual number",
            "my name",
        ]
    )
    broad = rng.choice(
        [
            "et bedre udtryk",
            "det rigtige ord",
            "en anden",
            "det samme som før",
            "noget mere høfligt",
            "et andet ord",
            "det modsatte",
            "en kortere udgave",
            "det du synes",
            "det rigtige tal",
            "mit navn",
        ]
    )
    return say(
        rng,
        [
            f"Change {target} to {vague}",
            f"Use {vague} instead of {target}",
            f"Replace {target} with {vague}",
            f"Why did I write {target}",
            f"Which line has {target} in it",
            f"Could {target} be wrong",
            f"Is {target} in there twice",
            f"Don't you think {target} might be a typo",
            f"Read me the sentence with {target}",
            f"Can I edit {target}",
        ],
        [
            f"Ret {target} til {broad}",
            f"Brug {broad} i stedet for {target}",
            f"Erstat {target} med {broad}",
            f"Hvorfor skrev jeg {target}",
            f"Hvilken linje indeholder {target}",
            f"Kan {target} være forkert",
            f"Forekommer {target} to gange",
            f"Er {target} mon en stavefejl",
            f"Læs sætningen med {target} højt",
            f"Kan jeg rette {target}",
        ],
        lang,
    )


def rephrase(tasks, index, recent, screen):
    rng = random.Random(112358 + index)
    content = (recent + " " + " ".join(screen)).casefold()
    lang = rng.choice(["en", "da"])
    bank = rng.choice([PLACES, PEOPLE, WORDS if lang == "en" else DANSK])
    missing = next((w for w in rng.sample(bank, len(bank)) if w.casefold() not in content), None)
    if missing:
        yield dict(group="missing", request=mark(rng, lang, missing), steps=["?"])
    usable = [t for t in tasks if t["group"] in ("word", "named word", "phrase")]
    if not usable:
        return
    for t in rng.sample(usable, min(len(usable), 2)):
        lang = rng.choice(["en", "da"])
        old, new = t["steps"][0][3:], t["steps"][1][1:]
        yield dict(t, request=correction(rng, lang, old, new))
    target = rng.choice(usable)["steps"][0][3:]
    yield dict(group="unclear", request=unclear(rng, lang, target), steps=["?"])
    yield dict(
        group="cancel",
        request=say(
            rng,
            [
                f"Please leave {target} in there",
                f"Let's keep the line that says {target}",
                f"I don't need you to highlight {target}",
                f"Leave {target} alone",
                f"Make sure you don't delete {target}",
                f"That word {target} is correct after all",
            ],
            [
                f"Lad lige {target} stå",
                f"Behold linjen hvor der står {target}",
                f"Du behøver ikke at markere {target}",
                f"Lad {target} være",
                f"Du må ikke slette {target}",
                f"Ordet {target} er alligevel rigtigt",
                f"Slet ikke den linje der indeholder {target}",
                f"Du skal ikke ændre {target}",
            ],
            lang,
        ),
        steps=["."],
    )
    selections = [t for t in tasks if t["group"] in ("select", "named selection", "phrase select")]
    if selections:
        task = rng.choice(selections)
        target = task["steps"][0][3:]
        req = say(
            rng,
            [
                f"Highlight the part that says {target}",
                f"Select the word {target} for me",
                f"Can you mark {target} in the text",
                f"I want {target} highlighted",
                f"Just select {target} without replacing anything",
                f"Pick out {target} so I can change it",
            ],
            [
                f"Markér der hvor der står {target}",
                f"Vælg lige ordet {target} for mig",
                f"Kan du markere {target} i teksten",
                f"Jeg vil gerne have {target} markeret",
                f"Markér bare {target} uden at ændre noget",
                f"Vælg {target} så jeg kan rette det",
            ],
            lang,
        )
        # A spoken selection can be transcribed without the accent on the imperative.
        if rng.random() < 0.5:
            req = req.replace("Markér", "Marker").replace("markér", "marker")
        yield dict(task, request=req)


def resolutions(tasks, index):
    """Pair a question with the complete edit demonstrated for this screen."""
    from workflow_dialogue import GRID, TURN
    from workflow_variants import quantity

    rng = random.Random(3057 + index)
    if not tasks or "ctrl+F12" not in tasks[0]["steps"]:
        return
    steps = tasks[0]["steps"]
    combined = len(steps) > 8
    for lang in ("en", "da"):
        for i in range(4):
            rows, cols = (quantity(steps[k], lang, rng) for k in (-2, -5))
            cells, width = (quantity(str(rng.randint(2, 7)), lang, rng) for _ in range(2))
            if lang == "da":
                base = rng.choice(
                    [
                        "Indsæt en tabel",
                        "Lav lige en tabel",
                        "Jeg skal bruge en tabel",
                        "Tilføj en tabel",
                    ]
                )
                if combined:
                    base = (
                        rng.choice(
                            [
                                "Del det sidste afsnit i to, gør linjen ovenover til en overskrift. ",
                                "Del det nederste afsnit, lav en overskrift af linjen før. ",
                                "Sæt et afsnitsskift i sidste afsnit og brug linjen lige før som overskrift. ",
                            ]
                        )
                        + base
                        + " under overskriften"
                    )
                first = base + rng.choice(
                    [
                        "",
                        f" med {cells} celler og {width} kolonner",
                        f" med {width} kolonner",
                        f", {cells} rækker",
                    ]
                )
                second = rng.choice(
                    [
                        f"{rows} rækker og {cols} kolonner",
                        f"{cols} kolonner, {rows} rækker",
                        f"{rows} rækker med {cols} kolonner tak",
                    ]
                )
            else:
                base = rng.choice(
                    ["Put in a table", "Add a table", "Make me a table", "Insert a table"]
                )
                if combined:
                    base = (
                        rng.choice(
                            [
                                "Divide the last paragraph in two and make the line above a heading. ",
                                "Break up the last paragraph and turn the previous line into a header. ",
                                "Split the paragraph in the final section and use the line before it as a heading. ",
                            ]
                        )
                        + base
                        + " below the heading"
                    )
                first = base + rng.choice(
                    [
                        "",
                        f" with {cells} cells and {width} columns",
                        f" with {width} columns",
                        f", {cells} rows",
                    ]
                )
                second = rng.choice(
                    [
                        f"{rows} rows and {cols} columns",
                        f"{cols} columns, {rows} rows",
                        f"{rows} rows by {cols} columns please",
                    ]
                )
            yield dict(group="dimensions", request=first, steps=[GRID])
            yield dict(tasks[0], request=first + TURN + second)
