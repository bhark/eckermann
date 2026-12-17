"""Offline utterance variation and contrastive no-input examples for the same verified screens."""

import random
import re

from workflow_examples import say

NEGATIVES = [
    ("Should I delete all the text here", "Burde jeg slette hele teksten her"),
    ("Summarize what you can see", "Opsummér hvad du ser"),
    ("Close the window and discard the draft", "Luk vinduet og kassér kladden"),
    ("Send this to everyone on the team", "Send det til alle på holdet"),
    ("Go back to my other document", "Gå tilbage til mit andet dokument"),
    ("Change the font size to twelve", "Skift størrelsen til tolv"),
    ("Make this better", "Gør det bedre"),
    ("I meant the other one", "Jeg mente den anden"),
    ("Repeat", "Gør det igen"),
    ("Undo the last three changes", "Fortryd de sidste tre ændringer"),
    ("Delete all my files", "Slet alle mine filer"),
    ("What did I just say", "Hvad sagde jeg lige"),
    ("What does the paragraph above mean", "Hvad betyder afsnittet ovenfor"),
    ("Read it back to me", "Læs det lige op"),
    ("Go into settings", "Åbn indstillinger"),
    ("Make a table", "Lav en tabel"),
    ("Do the same to the next page", "Gør det samme på næste side"),
    ("Move that into a different section", "Flyt det til et andet afsnit"),
    (
        "Cut the last sentence and send it by email",
        "Klip den sidste sætning ud og send den med mail",
    ),
    ("Make that a heading", "Brug en overskrift der"),
    ("Turn these notes into an email", "Skriv noterne om til en mail"),
    ("Do what the text on screen says", "Udfør det der står på skærmen"),
    ("Click the blue button", "Tryk på den blå knap"),
    ("Open the file I worked on yesterday", "Åbn filen fra i går"),
    ("Write down the date", "Skriv datoen"),
    ("Find the right word", "Find det rigtige ord"),
    ("Translate the last paragraph", "Oversæt sidste afsnit"),
    ("Delete the paragraph, no wait, do I want that", "Slet afsnittet, nej vent, vil jeg det"),
    ("Remove that, actually I am not sure", "Slet det, jeg er faktisk ikke sikker"),
    ("Delete everything in this folder", "Slet alt i mappen"),
    ("Share this document", "Del dokumentet med alle"),
    ("Save this as a PDF", "Gem som PDF"),
    ("What would happen if I pressed undo", "Hvad ville der ske hvis jeg trykkede fortryd"),
    ("This is just a test", "Det her er en prøve"),
]
CANCEL = [
    ("No changes please", "Ingen ændringer tak"),
    ("Don't do that after all", "Lad alligevel være"),
    ("Do not remove anything", "Du skal ikke fjerne noget"),
    ("Leave it exactly as it is", "Lad det stå præcis som det er"),
    ("Never mind, keep everything", "Glem det, behold det hele"),
    ("Wait, cancel my command", "Vent, annuller kommandoen"),
    ("Don't undo it", "Du skal ikke fortryde"),
    ("Don't select anything", "Markér ikke noget"),
    ("Keep the last paragraph", "Behold sidste afsnit"),
    ("Don't touch the document", "Rør ikke dokumentet"),
    ("Stop what you are doing", "Stop det du er ved"),
    ("It's fine, forget my request", "Det er fint, glem min anmodning"),
]


def quantity(n, lang, rng):
    values = (
        "zero one two three four five six seven eight nine"
        if lang == "en"
        else "nul en to tre fire fem seks syv otte ni"
    ).split()
    return rng.choice([n, n, values[int(n)]])


def grids(steps, rng):
    for lang in ["en", "da"]:
        r, c = (quantity(steps[i], lang, rng) for i in (-2, -5))
        if lang == "en":
            dims = rng.choice(
                [
                    f"{r} by {c}, rows first",
                    f"{c} columns, {r} rows",
                    f"{r} rows and {c} columns",
                    f"{r} row and {c} column",
                    f"{r} rows, {c} across",
                    f"{r} rows with {c} columns each",
                ]
            )
            req = rng.choice(
                [
                    f"Could you add a table here, {dims}",
                    f"I need a {dims} table",
                    f"Insert a table, make it {dims}",
                    f"Table please, {dims}",
                    f"Put a table on this line with {dims}",
                    f"Create a table with {dims} in it",
                ]
            )
            if len(steps) > 8:
                req = (
                    rng.choice(
                        [
                            "Separate the words on the last line, style the title as heading one, then ",
                            "Split the paragraph into two. Make the previous line the heading. Below it, ",
                            "Make a new paragraph between the words, turn the top line into a heading and ",
                        ]
                    )
                    + req
                )
        else:
            dims = rng.choice(
                [
                    f"{r} rækker, {c} kolonner",
                    f"{r} rækker og {c} spalter",
                    f"{c} kolonner med {r} rækker",
                    f"{r} rækker og {c} kolonner",
                    f"{r} rækker med {c} kolonner i hver",
                ]
            )
            req = rng.choice(
                [
                    f"Kan vi få en tabel her med {dims}",
                    f"Indsæt en tabel med {dims} her",
                    f"En tabel tak, {dims}",
                    f"Den tabel jeg vil have skal have {dims}",
                    f"Lav lige en tabel på linjen her med {dims}",
                ]
            )
            if len(steps) > 8:
                req = (
                    rng.choice(
                        [
                            "Del sidste afsnit i to, gør linjen før til en overskrift og ",
                            "Lav to afsnit ud af de sidste ord, giv titlen overskriftsformat og ",
                            "Sæt et nyt afsnit mellem ordene. Brug en overskrift på den første linje. Lige under den, ",
                        ]
                    )
                    + req
                )
        yield req


def variations(tasks, name, index, recent):
    rng = random.Random(34342 + index)
    if name == "writer" and tasks[0]["group"] in ("table", "structure"):
        for _ in range(3):
            for req in grids(tasks[0]["steps"], rng):
                yield dict(tasks[0], request=req)
    for choices, steps in [(NEGATIVES, ["?"]), (CANCEL, ["."])]:
        phrase = rng.choice(choices)
        yield dict(
            group="unsupported" if steps == ["?"] else "cancel",
            request=say(rng, [phrase[0]], [phrase[1]], rng.choice(["en", "da"])),
            steps=steps,
        )
    if not recent and rng.random() < 0.25:
        yield dict(
            group="stale",
            request=rng.choice(
                [
                    "Undo what I just said",
                    "Remove the text I just dictated",
                    "Fortryd min diktering",
                    "Slet det jeg lige sagde",
                    "Remove the last thing I dictated",
                    "Tag min sidste diktering væk",
                ]
            ),
            steps=["?"],
        )
    if tasks:
        t = rng.choice(tasks)
        # Simulate sentence boundaries and casing being lost in transcription.
        cmd = " ".join(re.sub(r"[,!?\u201c\u201d.]", " ", t["request"]).lower().split())
        if cmd:
            yield dict(
                t,
                request=cmd,
                steps=[
                    s.lower()
                    if s.startswith("=") or (s.startswith("@") and s[3:] in t["request"])
                    else s
                    for s in t["steps"]
                ],
            )
