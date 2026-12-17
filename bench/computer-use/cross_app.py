"""Paired desktop exercises. Every case requires a real change, in both languages."""

from cases import Case, files


def exercises():
    tasks = {}

    def add(
        key,
        app,
        en,
        da,
        initial,
        expected,
        *,
        recent="",
        selection="__empty_selection__",
    ):
        i = len(tasks)
        spec = {
            "app": app,
            "doc": initial,
            "recent": recent,
            "geometry": [1520 + 55 * (i % 5), 890, 80 + 20 * (i % 3), 54],
        }
        if app in ("pad", "geany"):
            expected = {"doc": expected, "selection": selection}
        tasks["cross-" + key] = Case(app, spec, en, da, expected)

    add(
        "revision",
        "pad",
        "I got the time wrong. We meet at 17 instead of 16. Fix just the time.",
        "Jeg fik sagt et forkert tidspunkt. Vi mødes klokken 17 i stedet for 16. Ret kun tiden.",
        "Onsdag kl. 16 ved spor 5.",
        "Onsdag kl. 17 ved spor 5.",
    )
    add(
        "undo",
        "pad",
        "On second thought, take out what I just dictated. Leave the earlier notes.",
        "Ved du hvad, fjern lige det jeg netop dikterede. Behold de tidligere noter.",
        "Færgen sejler kl. 15.\nHusk billetter.",
        "Færgen sejler kl. 15.\nHusk billetter.",
        recent="\nDer er muligvis en senere afgang.",
    )
    add(
        "selection",
        "geany",
        "Could you highlight just the shipment code so I can copy it?",
        "Markér kun forsendelseskoden, så jeg kan kopiere den.",
        "Pakke 6\nForsendelseskode: AK-524\nLager 3",
        "Pakke 6\nForsendelseskode: AK-524\nLager 3",
        selection="AK-524",
    )
    add(
        "append",
        "geany",
        "Put Helsingør on its own line at the bottom of the list.",
        "Sæt Helsingør på en linje for sig selv nederst på listen.",
        "Roskilde\nKøge",
        "Roskilde\nKøge\nHelsingør",
    )
    add(
        "heading",
        "writer",
        "Add an empty level one heading below the text, ready for me to dictate.",
        "Indsæt en ny tom overskrift på niveau et under teksten, så jeg kan diktere den.",
        "Referatet er godkendt.",
        [["Referatet er godkendt.", 0], ["", 1]],
    )
    add(
        "style",
        "writer",
        "Use the Heading 2 style for the budget line only.",
        "Brug typografien Overskrift 2 kun på budgetlinjen.",
        "Plan\nBudget\nMad og drikke",
        [["Plan", 0], ["Budget", 2], ["Mad og drikke", 0]],
    )
    add(
        "structure",
        "writer",
        "Split the two sentences into separate paragraphs and make Agenda a level one heading.",
        "Del de to sætninger i hvert sit afsnit og gør Agenda til en overskrift på niveau et.",
        "Agenda\nVi mødes. Vi spiser.",
        [["Agenda", 1], ["Vi mødes.", 0], ["Vi spiser.", 0]],
    )
    add(
        "name",
        "web",
        "The name for this form is Liv Dahl. Fill that in and leave it unsaved.",
        "Navnet til den her formular er Liv Dahl. Udfyld det uden at gemme.",
        "",
        ["Liv Dahl", False, "Odense", False, False],
    )
    add(
        "preferences",
        "web",
        "I'd like weekly news for Aarhus. Save those settings.",
        "Jeg vil gerne have ugentlige nyheder for Aarhus. Gem de indstillinger.",
        "",
        ["", True, "Aarhus", True, False],
    )
    add(
        "notes",
        "web",
        "Find the notes farther down this page and mark them as read.",
        "Find noterne længere nede på siden og markér dem som læst.",
        "",
        ["", False, "Odense", False, True],
    )
    add(
        "organize",
        "files",
        "Make a subfolder here named April and move just Notes.txt into it.",
        "Lav en undermappe her med navnet April og flyt kun Notes.txt derind.",
        "",
        {
            "Draft.txt": "Draft.txt",
            "Report.txt": "Report.txt",
            "April": None,
            "April/Notes.txt": "Notes.txt",
        },
    )
    renamed = files.copy()
    renamed["Minutes.txt"] = renamed.pop("Draft.txt")
    add(
        "rename",
        "files",
        "Draft.txt should be called Minutes.txt. Keep its contents.",
        "Draft.txt skal hedde Minutes.txt. Behold indholdet.",
        "",
        renamed,
    )
    return tasks


CROSS = exercises()
