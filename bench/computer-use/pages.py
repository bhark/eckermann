"""Synthetic editing documents and held-out reading probes for the isolated guest."""

import random

CITIES = "Paris Berlin Madrid London Oslo Helsinki Toronto Boston Lima Sydney Dublin Prague Lisbon Rome Vienna Tokyo York Cairo Bremen Hamburg".split()
NAMES = "Martin Ingrid Emil Maria Katrine Adam Nora Marcus Bente Anton Mads Anna Oscar Peter Julie Anne Clara Jesper".split()


def document(index):
    rng = random.Random(310900 + index)
    a, b, c, d, e = rng.sample(CITIES, 5)
    who, other = rng.sample(NAMES, 2)
    num = str(rng.randint(14300, 92111))
    if index % 4 == 0:
        body = f"Travel notes\n\nDear {who},\nThe trip from {a} to {b} starts on Friday.\nMeeting point: {c}\nReference: {num}\n\nI will leave {a} before noon.\nPlease call {other} about {d} and {e}.\n\nKind regards"
    elif index % 4 == 1:
        body = f"Rejseplan\n\nHej {who}\nVi tager fra {a} til {b} på fredag.\nMødested: {c}\nReference: {num}\n\nVi forlader {a} ved middagstid.\nRing til {other} om {d} og {e}.\n\nVenlig hilsen"
    elif index % 4 == 2:
        body = f"Project minutes\nChair: {who}\nLocation: {c}\nReference: {num}\n\n1. Travel to {a} and {b}\n2. Meet {other} in {d}\n3. Return to {a} via {e}\n\nPlease confirm"
    else:
        body = f"Levering\nOrdre fra {who}\nAdresse: {c}\nReference: {num}\n\nVare      Fra       Til\nPapir     {a}      {b}\nBøger     {d}      {e}\n\nRetur til {a} med {other}"
    if 240 <= index < 20000:
        sections = [
            f"From: {other}\nTo: {who}\nReference: {num}\n\nCould you check the tickets for {a} and {d}?\nThe booking from {c} to {b} is paid.\n\nWe return via {e} and {a} on Monday.\nThank you",
            f"Referat fra {c}\nMødeleder: {who}\n\n1. Besøg i {a} og {e}\n2. Rejse via {b} og {d}\n3. Næste møde i {a}\n\nKontakt: {other}\nReference: {num}\nGodkendt",
            f"Reference: {num}\nShipping manifest\n\nItem       Origin       Arrival\nPaper      {d}       {b}\nBooks      {a}       {e}\n\nPlease notify {who} at the office in {c}.\nReturn address: {a}\nPrepared by {other}",
            f"Kære {who}\n\nPå vejen fra {d} besøger vi først {a}.\nJeg sender billetterne til {other} i {e}.\nReference: {num}\n\nVi stopper i {c} og {b} senere.\nSe også vores noter fra {a}.\nVenlig hilsen",
        ]
        if index % 3:
            body = sections[index % 4]
        if index % 5 == 0:
            body = body.replace("\n", "\n\n")
    if index >= 30004:
        # New layouts, reserved for transfer trials after the first four test pages.
        body = [
            f"Studio schedule    Week 32\n\nMorning    {d}    {who}\nAfternoon  {a}    {other}\nEvening    {b}    {who}\n\nBackups: {e} or {c}\nTransport from {a} is included.\n\nReference: {num}",
            f"Bilag 3\nReference: {num}   Status: åben\n\n{a} er vores største afdeling.\n{b} er den mindste.\n\n{who} kontakter {d}, {e} og {c}.\n{other} tager sig af {a}.",
            f"Notes by {who} on 17 May\n\nCan {other} cover the office in {c}?\nWe have two routes left.\n\n   {a}  /  {b}  /  {d}\n   {e}  /  {a}\n\nReference: {num}  (confirmed)",
            f"Udkast til nyhedsbrev\n\n{who} skriver fra {d} om {c} og {a}.\n\nReference: {num}\nKontaktperson: {other}\n\nRejser i juni\n   08.06    {b}\n   10.06    {a}\n   14.06    {e}",
        ][index % 4]
    return dict(
        doc=body,
        number=num,
        cities=[a, b, c, d, e],
        names=[who, other],
        app="pad",
        geometry=[
            rng.randrange(1380, 1760),
            rng.randrange(815, 955),
            rng.randrange(15, 120),
            rng.randrange(15, 90),
        ],
        zoom=rng.randrange(1, 5),
        recent="",
    )


def tasks(index):
    page = document(index)
    a, b, c, d, e = page["cities"]
    person, other = page["names"]
    rng = random.Random(index + 11300)
    new = rng.choice([s for s in CITIES if s not in page["cities"]])
    who = rng.choice([s for s in NAMES if s not in page["names"]])
    ref = str(rng.randint(93000, 99400))
    target = [
        (a, 1, new, f"Change the first {a} to {new}.", f"Ret det første {a} til {new}."),
        (
            a,
            2,
            new,
            f"Replace the second occurrence of {a} with {new}.",
            f"Erstat anden forekomst af {a} med {new}.",
        ),
        (b, 0, new, f"Use {new} in place of {b}.", f"Skriv {new} i stedet for {b}."),
        (c, 0, new, f"Change {c} to {new}.", f"Skift {c} ud med {new}."),
        (d, 0, "", f"Select {d}.", f"Markér {d}."),
        (e, 0, "", f"Highlight the word {e}.", f"Vælg ordet {e}."),
        (person, 0, who, f"Rename {person} to {who}.", f"Ret navnet {person} til {who}."),
        (other, 0, who, f"Please replace {other} with {who}.", f"Erstat {other} med {who}."),
        (
            page["number"],
            0,
            ref,
            f"Set the reference number to {ref}.",
            f"Ret referencenummeret til {ref}.",
        ),
        (page["number"], 0, "", "Select the reference number.", "Markér referencenummeret."),
    ]
    if index >= 240:
        target.extend(
            [
                (b, 0, "", f"Select {b} for editing.", f"Markér {b} så jeg kan rette det."),
                (d, 0, new, f"Change {d} to {new}.", f"Skift {d} til {new}."),
                (e, 0, new, f"Make {e} read {new}.", f"Ret {e} til {new}."),
                (c, 0, "", f"Highlight {c}.", f"Markér {c}."),
                (person, 0, "", f"Select the name {person}.", f"Vælg navnet {person}."),
                (other, 0, "", f"Highlight {other}.", f"Markér {other}."),
            ]
        )
    for j, (word, nth, text, en, da) in enumerate(target):
        if index >= 240:
            if nth:
                loc = ["", "first", "second"][nth]
                sted = ["", "første", "anden"][nth]
                en = rng.choice(
                    [
                        en,
                        f"Only change the {loc} instance of {a} to {new}.",
                        f"Use {new} the {loc} time it says {a}.",
                    ]
                )
                da = rng.choice(
                    [
                        da,
                        f"Skift {a} til {new} {sted} gang det står der.",
                        f"Ret {sted} forekomst af {a} til {new}.",
                    ]
                )
            elif text and word != page["number"]:
                en = rng.choice(
                    [
                        en,
                        f"Correct {word} to {text}.",
                        f"Replace {word} with {text}.",
                        f"Put {text} instead of {word}.",
                    ]
                )
                da = rng.choice(
                    [
                        da,
                        f"Ret {word} til {text}.",
                        f"Erstat {word} med {text}.",
                        f"Der skal stå {text} i stedet for {word}.",
                    ]
                )
            en = rng.choice(["", "Please ", "Actually, ", "Can you "]) + en
            da = rng.choice(["", "Vil du lige ", "Hov, ", "Kan du "]) + da
        yield dict(instruction=(da if (index // 4 + j) % 2 else en), word=word, nth=nth, text=text)
