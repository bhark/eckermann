"""Fixed stress cases for OCR ambiguity, ordinal edits and selection endpoints."""


def examples():
    # Keep duplicate and unique conditions separate. A missing match on the
    # first line must never cause an edit on the last line by accident.
    pairs = [
        ("væksthuse", "planter"),
        ("lærere", "elever"),
        ("sæson", "periode"),
        ("rødgrød", "honning"),
        ("sømænd", "matroser"),
        ("forår", "sommer"),
        ("smør", "ost"),
        ("øl", "vin"),
        ("Århus", "Viborg"),
        ("Malmö", "Stockholm"),
        ("København", "Odense"),
        ("Sønderborg", "Randers"),
        ("offices", "studios"),
        ("tickets", "passes"),
        ("illusions", "portraits"),
        ("conference", "meeting"),
    ]
    for i, (word, new) in enumerate(pairs):
        for first in (True, False):
            initial = f"Dagens emne er {word} på Fyn.\nDeltagere fra Roskilde.\nAndre emner om {word} til fredag."
            a = "første" if first else "andet"
            b = "first" if first else "second"
            req = f"Ret det {a} {word} til {new}" if i % 2 else f"Change the {b} {word} to {new}"
            sep = initial.find(word) if first else initial.rfind(word)
            expected = initial[:sep] + new + initial[sep + len(word) :]
            yield f"ordinal-{i}-{int(first)}", i % 4, initial, req, expected, None
    phrases = [
        "coffee machine",
        "blueberries and cream",
        "river crossing",
        "school trip",
        "metal gate",
        "conference room",
        "train station",
        "paper clips",
        "den røde cykel",
        "sidste møde",
        "åbne pladser",
        "næste sommer",
    ]
    marks = [("", "."), ("", ","), ("(", ")"), ("", "!"), ("“", "”"), ("", "")]
    for i, phrase in enumerate(phrases):
        for k in range(4):
            left, right = marks[(i + k) % len(marks)]
            text = (
                f"Notebook\nSubject of the day\nConsider the {left}{phrase}{right}\nThen call home."
            )
            req = f"Markér ordene {phrase}" if (i + k) % 2 else f"Select the words {phrase}"
            yield f"phrase-{i}-{k}", k, text, req, text, phrase
