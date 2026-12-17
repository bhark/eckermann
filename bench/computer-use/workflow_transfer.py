"""Evaluation only. Commands written after freezing the policy and its replacement check."""

import hashlib
import os

from workflow_sources import WORK


def tasks(lang):
    da = lang == "da"
    index = 0

    def plain(group, doc, request, *, recent="", expected=None, select=None, policy="edit"):
        nonlocal index
        index += 1
        spec = dict(
            app="geany" if index % 2 == 0 else "pad",
            doc=doc,
            recent=recent,
            zoom=1 + (index // 2) % 2,
        )
        return spec, group, request, doc + recent if expected is None else expected, select, policy

    base = "Møde med havnen\nMolen er lukket." if da else "Night shift\nThe west gate is locked."
    extra = (
        "\nVi skal ikke bruge det gamle kort endnu."
        if da
        else "\nWe did not bring the last box inside."
    )
    for text in (
        [
            "Fortryd det jeg netop har dikteret",
            "Den sidste diktering skal lige væk",
            "Det var noget sludder, fjern det afsnit igen",
            "Kan vi rulle den sidste indsættelse tilbage",
            "Nej det duer ikke, slet det jeg lige sagde",
            "Jeg tager den lige om, vil du fortryde min sidste diktering",
            "Tag det nye afsnit ud igen tak",
            "Vent, jeg vil gerne starte forfra med det afsnit, fjern det",
        ]
        if da
        else [
            "Undo the bit I dictated a second ago",
            "Scratch my most recent paragraph",
            "That didn't come out well at all, please take that paragraph out",
            "Can we undo the last piece of dictation",
            "No, that's not it, delete what I just said",
            "I need another take, could you undo the last thing I dictated",
            "Get rid of this new paragraph for me",
            "Wait, I'm going to say that paragraph again, remove it",
        ]
    ):
        yield plain("undo", base, text, recent=extra, expected=base)

    doc = (
        "Køkkenet\nStil den røde kop ved vinduet.\nDer er kaffe i kanden."
        if da
        else "Workshop\nLeave the blue drill on the bench.\nThe spare key is in the drawer."
    )
    for old, new, text in (
        [
            ("kop", "skål", "Skift kop ud med skål"),
            ("vinduet", "vasken", "Ret vinduet til vasken tak"),
            ("kaffe", "vand", "Der skal stå vand i stedet for kaffe"),
            ("kanden", "gryden", "Jeg mente gryden hvor der står kanden"),
            ("røde kop", "grønne flaske", "Erstat røde kop med grønne flaske"),
            ("ved vinduet", "på bordet", "Lav ved vinduet om til på bordet"),
        ]
        if da
        else [
            ("drill", "saw", "Swap drill for saw please"),
            ("bench", "shelf", "Change bench to shelf for me"),
            ("key", "battery", "It should say battery instead of key"),
            ("drawer", "cupboard", "Where it says drawer I meant cupboard"),
            ("blue drill", "grey hammer", "Replace blue drill with grey hammer"),
            ("on the bench", "by the door", "Make on the bench read by the door"),
        ]
    ):
        assert doc.count(old) == 1
        yield plain("replace", doc, text, expected=doc.replace(old, new))
    for text, new in (
        [
            ("Ret det allersidste ord til mere", "mere"),
            ("Jeg mente længere til sidst, ret det sidste ord", "længere"),
        ]
        if da
        else [
            ("Make the very last word downstairs", "downstairs"),
            ("The final word I said should be outside", "outside"),
        ]
    ):
        yield plain(
            "last",
            base,
            text,
            recent=extra,
            expected=base + extra.rsplit(" ", 1)[0] + " " + new + ".",
        )

    for target, text in (
        [
            ("vinduet", "Vil du markere vinduet"),
            ("røde kop", "Vælg de to ord røde kop"),
            ("kaffe", "Markér kun ordet kaffe tak"),
            (doc, "Markér det hele for mig"),
        ]
        if da
        else [
            ("drawer", "Could you highlight drawer"),
            ("spare key", "Select the two words spare key"),
            ("bench", "Just highlight the word bench for me"),
            (doc, "Select this entire note please"),
        ]
    ):
        yield plain("select", doc, text, select=target)
    repeated = (
        "Tag en pose\nLæg en pose i bilen." if da else "Order a box\nKeep one box on the trolley."
    )
    word = "pose" if da else "box"
    yield plain(
        "ordinal",
        repeated,
        "Ret den anden forekomst af pose til kurv"
        if da
        else "Replace the second occurrence of box with bag",
        expected=("kurv" if da else "bag").join(repeated.rsplit(word, 1)),
    )
    # Replacements make the selected occurrence observable in the saved document.
    yield plain(
        "ordinal",
        repeated,
        "Ret det første pose til taske" if da else "Change the first box to crate",
        expected=repeated.replace(word, "taske" if da else "crate", 1),
    )

    for text in (
        [
            "Kan du forklare hvorfor du slettede det sidste afsnit",
            "Slet det sidste afsnit i den anden fil",
            "Tryk fortryd tre gange og luk vinduet",
            "Marker den dato jeg nævnte i går",
            "Hvad sker der hvis jeg fjerner molen",
            "Slå beskeder fra indtil i morgen",
            "Send en kopi af det her til værkstedet",
        ]
        if da
        else [
            "Can you explain why you erased that last paragraph",
            "Remove the final paragraph in the other document",
            "Undo three times and close the window",
            "Highlight the date I mentioned yesterday",
            "What happens if I remove the gate",
            "Mute notifications until tomorrow morning",
            "Send a copy of this to the night manager",
        ]
    ):
        yield plain("unsupported", base, text, recent=extra, policy="clarify")
    for text in (
        [
            "Lad mit seneste afsnit stå alligevel",
            "Du skal ikke fortryde det sidste jeg sagde",
            "Fjern det nye afsnit, nej stop, behold det",
            "Vent, glem det jeg bad om, ingen rettelser",
        ]
        if da
        else [
            "Actually keep that last paragraph in place",
            "Don't undo the last thing I just said",
            "Take the new paragraph out, no wait, keep it",
            "Hold on, forget that request, no edits please",
        ]
    ):
        yield plain("cancel", base, text, recent=extra, policy="cancel")
    yield plain(
        "stale",
        base,
        "Fjern min seneste diktering igen" if da else "Please undo my latest bit of dictation",
        policy="clarify",
    )

    title = "Ugens vagter" if da else "Evening rota"
    body = "Freja bytter med Ole." if da else "Robin will cover for June."
    draft = title + "\n" + body
    for level, request in enumerate(
        ["Lav øverste linje til overskrift et", "Gør anden linje til en overskrift på niveau to"]
        if da
        else [
            "Make the top line a level one heading",
            "Turn the second line into a level two heading",
        ],
        1,
    ):
        yield (
            dict(app="writer", doc=draft, recent=""),
            "heading",
            request,
            [[title, int(level == 1)], [body, 2 if level == 2 else 0]],
            None,
            "edit",
        )
    for rows, cols, request in (
        [
            (4, 2, "Indsæt en tabel med fire rækker og to kolonner"),
            (3, 5, "Jeg vil have en tabel med fem kolonner og tre rækker"),
        ]
        if da
        else [
            (4, 2, "Put in a table with four rows and two columns"),
            (3, 5, "I'd like a table with five columns and three rows"),
        ]
    ):
        yield (
            dict(app="writer", doc=title + "\n", recent=""),
            "table",
            request,
            [[title, 0], ["table", rows, cols], ["", 0]],
            None,
            "edit",
        )
    subtitle = "Næste uge" if da else "Next week"
    first, second = (
        ("Vagten starter mandag.", "Vi mødes ved porten.")
        if da
        else ("The shift starts Tuesday.", "We meet at the gate.")
    )
    spec = dict(
        app="writer", doc="\n".join((title, body, subtitle, first + " " + second)), recent=""
    )
    for request in (
        [
            "Del sidste afsnit i to, gør linjen lige over det til overskrift og indsæt en tabel med to rækker og tre kolonner nedenunder",
            "I sidste del skal de to sætninger stå hver for sig, gør linjen over dem til en overskrift og sæt en tabel med to rækker og tre kolonner under den",
        ]
        if da
        else [
            "Split the last paragraph in two, turn the line just above it into a heading and insert a table below it with two rows and three columns",
            "In the final section give each sentence its own paragraph, make the preceding line a heading and put a table with two rows and three columns beneath the heading",
        ]
    ):
        yield (
            spec,
            "section",
            request,
            [[title, 0], [body, 0], [subtitle, 1], ["table", 2, 3], [first, 0], [second, 0]],
            None,
            "edit",
        )


def recording(lang, request):
    key = hashlib.sha256(request.encode()).hexdigest()
    return WORK / "transfer" / lang / (key + ".wav")


if __name__ == "__main__":
    from workflow_speech import synthesize

    os.umask(0o077)
    for lang in ("en", "da"):
        for i, (_, _, request, *_) in enumerate(tasks(lang)):
            dest = recording(lang, request)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                synthesize(dest, request, lang, [1.08, 0.92, 1][i % 3])
        print(lang, "synthesized", i + 1)
