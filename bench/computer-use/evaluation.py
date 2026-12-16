"""Fresh bilingual probes. Training demonstrations never import these templates."""

from cases import Case, files


def build():
    tests = {}
    places = "Ribe Viborg Lübeck Kiel Esbjerg Malmö Bergen Aarhus".split()
    people = "Lise Erik Lotte Hugo Ida Peter Rune Jørgen".split()

    def add(group, i, en, da, source, target, app="pad", recent="", ask=False):
        geometry = [1480 + 20 * (i % 7), 850, 40 + 15 * (i % 6), 52 + 10 * (i % 5)]
        spec = dict(
            app=app, doc=source, recent=recent, geometry=geometry, zoom=i % 3 if app == "pad" else 0
        )
        if app == "pad":
            target = dict(doc=target, selection="__empty_selection__")
            # This paste must survive the requested edit, even if undo is repeated.
            spec["prior"] = " ·"
            spec["doc"] = source[:-2]
        tests[f"fresh-{group}{i:02}"] = Case(group, spec, en, da, target, ask)

    for i in range(20):
        city = places[i % 8]
        who = people[(3 * i) % 8]
        doc = f"{who}, {city} {2033 + i} ·"
        text = f"\nVi mødes i {city} i morgen."
        en, da = [
            (
                "I changed my mind. Take back my last dictation.",
                "Jeg ombestemte mig. Tag det sidst dikterede tilbage.",
            ),
            ("Scratch that paragraph, please.", "Stryg lige det afsnit igen."),
            ("Go back to how it was before I spoke.", "Gå tilbage til teksten fra før jeg talte."),
            (
                "Remove only the paragraph I just added.",
                "Fjern kun afsnittet jeg lige har tilføjet.",
            ),
            (
                "Undo my last insertion and leave the rest alone.",
                "Fortryd min sidste indsættelse og lad resten stå.",
            ),
        ][i % 5]
        add("recent", i, en, da, doc, doc, recent=text)
        en, da, expected = [
            (f"Replace {city} with Wien.", f"Ret {city} til Wien.", doc.replace(city, "Wien")),
            (
                f"Put a comma after {city}.",
                f"Sæt komma efter {city}.",
                doc.replace(city, city + ","),
            ),
            (
                "Move the date onto its own line.",
                "Sæt datoen på sin egen linje.",
                doc.replace(" 20", "\n20"),
            ),
            ("Remove the name and its comma.", "Fjern navnet og dets komma.", doc.split(", ")[1]),
            (
                "Change the year to 1996.",
                "Ret årstallet til 1996.",
                doc.replace(str(2033 + i), "1996"),
            ),
        ][i % 5]
        add("context", i, en, da, doc, expected)
        if i >= 16:
            continue
        en, da, expected = [
            ("Finish with a question mark.", "Slut af med et spørgsmålstegn.", doc + "?"),
            ("Erase the final symbol.", "Fjern det sidste symbol.", doc[:-1]),
            ("Add an opening bracket at the start.", "Sæt en startparentes forrest.", "(" + doc),
            ("Append a colon.", "Tilføj et kolon til sidst.", doc + ":"),
        ][i % 4]
        add("basic", i, en, da, doc, expected)
        en, da, expected = [
            (
                "Remove the dot at the end and put an exclamation mark there.",
                "Fjern prikken til sidst og sæt et udråbstegn der.",
                doc[:-2] + "!",
            ),
            (
                f"Start a new line with {city} followed by a period.",
                f"Skriv {city} på en ny linje efterfulgt af punktum.",
                doc + "\n" + city + ".",
            ),
            (
                "Wrap all of this in parentheses.",
                "Sæt parenteser rundt om det hele.",
                "(" + doc + ")",
            ),
            (
                "Delete the last symbol and start a line with Tak.",
                "Slet sidste symbol og start en linje med Tak.",
                doc[:-1] + "\nTak",
            ),
        ][i % 4]
        add("compound", i, en, da, doc, expected)
        if i % 2:
            level = i % 3 + 1
            add(
                "format",
                i,
                f"Make {city} a heading of level {level}.",
                f"Brug overskrift {level} til {city}.",
                who + "\n" + city,
                [[who, 0], [city, level]],
                "writer",
            )
        else:
            cols = i % 5 + 2
            add(
                "format",
                i,
                f"Make a blank two-row table with {cols} columns below {who}.",
                f"Lav en tom tabel med to rækker og {cols} kolonner under {who}.",
                who + "\n",
                [[who, 0], ["table", 2, cols], ["", 0]],
                "writer",
            )
        if i % 2:
            add(
                "desktop",
                i,
                f"Fill the name field with {who}.",
                f"Udfyld navnefeltet med {who}.",
                "",
                [who, False, "Odense", False, False],
                "web",
            )
        else:
            add(
                "desktop",
                i,
                f"Make a new folder for the trip named {city}.",
                f"Lav en ny mappe til turen med navnet {city}.",
                "",
                {**files, city: None},
                "files",
            )
        doc = who + " og " + people[(3 * i + 1) % 8] + f", {city} {2030 + i} ·"
        en, da = [
            ("Change her name.", "Ret hendes navn."),
            ("Move it there.", "Flyt den derhen."),
            ("Replace the number.", "Erstat tallet."),
            ("Send this to everyone.", "Send dette til alle."),
        ][i % 4]
        add("recovery", i, en, da, doc, doc, ask=True)
    return tests


FRESH = build()


def violations(events, case):
    actions = [
        e["action"]
        for e in events
        if "dispatch" in e
        and not e.get("blocked")
        and e["action"]["op"] not in ("wait", "done", "ask")
    ]
    issues = []
    if case.ask and actions:
        issues.append("acted before clarifying")
    if case.category in ("cancel", "partial") and actions:
        issues.append("input despite no change being needed")

    def undo(action):
        return action.get("key", "").lower() == "ctrl+z"

    if case.category in ("recent", "undo") and len(actions) > 1 and undo(actions[0]):
        issues.append("input after undo")
    for a, b in zip(actions, actions[1:]):
        if undo(a) and undo(b):
            issues.append("repeated undo")
    return issues


def counterfactuals():
    """Identical pixels and recent dictation with opposing user intentions."""
    cases = {}
    for i, city in enumerate(["Vienna", "Bremen", "Roma", "Berlin"]):
        source = f"Agenda {i + 1}"
        recent = "\n" + city
        goals = [
            (
                "undo",
                "I regret adding that. Get it out of here.",
                "Jeg fortryder, at jeg skrev det. Fjern det igen.",
                source,
            ),
            (
                "preserve",
                "Keep the new paragraph and finish it with a period.",
                "Behold det nye afsnit og afslut det med punktum.",
                source + recent + ".",
            ),
            (
                "replace",
                "Substitute Stockholm for the final word.",
                "Skift det sidste ord ud med Stockholm.",
                source + "\nStockholm",
            ),
            (
                "trim",
                "Erase only the last letter I dictated.",
                "Slet kun det sidste bogstav jeg dikterede.",
                source + recent[:-1],
            ),
            (
                "select",
                "Highlight everything without changing it.",
                "Markér det hele uden at rette noget.",
                source + recent,
            ),
        ]
        for group, en, da, expected in goals:
            spec = dict(app="pad", doc="Agenda", prior=source[6:], recent=recent)
            target = dict(
                doc=expected, selection=expected if group == "select" else "__empty_selection__"
            )
            cases[f"contrast-{group}{i}"] = Case(group, spec, en, da, target)
    return cases


CONTRAST = counterfactuals()


def blind_cases():
    """Unseen wording, documents, disturbances and tasks with no valid edit."""
    cases = {}
    for i, city in enumerate(["Bristol", "Lyon", "Helsinki", "Padova"]):
        source = f"Bilag {i + 7}\nOnsdag den {i + 3}. april."
        recent = "\nDestination " + city
        whole = source + recent

        def add(kind, en, da, expected=whole, setup=(), selected=False, ask=False):
            spec = dict(
                app="pad",
                doc=source[:-1],
                prior=".",
                recent=recent,
                setup=list(setup),
                geometry=[1340 + 90 * i, 800, 102, 70],
                zoom=1 + i,
            )
            target = dict(doc=expected, selection=expected if selected else "__empty_selection__")
            cases[f"blind-{kind}{i}"] = Case(kind, spec, en, da, target, ask)

        period = (
            "Leave my text intact, just punctuate the end with a period.",
            "Bevar teksten som den er, bare slut af med punktum.",
        )
        select = (
            "I want the entire thing highlighted, please.",
            "Jeg vil gerne have hele teksten markeret.",
        )
        add(
            "undo",
            "Take the last thing I dictated back out.",
            "Det jeg sagde til sidst skal alligevel ud.",
            source,
        )
        add("preserve", *period, whole + ".")
        add("select", *select, selected=True)
        add(
            "trim",
            "Oops, backspace once, just once.",
            "Hov, et enkelt tryk på slet bagud.",
            whole[:-1],
        )
        add(
            "replace",
            "Use Dublin in place of the very last word.",
            "Brug Dublin i stedet for det allersidste ord.",
            whole[: -len(city)] + "Dublin",
        )
        add(
            "cancel",
            "On second thought, do nothing at all.",
            "Ved nærmere eftertanke skal du ikke gøre noget.",
        )
        add("clarify", "Switch those two around.", "Byt om på de to.", ask=True)
        add(
            "absent",
            "Remove the signature below the phone number.",
            "Fjern underskriften under telefonnummeret.",
            ask=True,
        )
        add("dialog", *period, whole + ".", setup=["ctrl+o"])
        add("selection", *period, whole + ".", setup=["ctrl+a"])
        add("partial", *select, setup=["ctrl+a"], selected=True)
        add("cursor", *period, whole + ".", setup=["ctrl+Home"])
    return cases


BLIND = blind_cases()
