"""Generate bilingual fixtures and exact expected document states for training only."""

import json
import random
import re
import textwrap
from functools import lru_cache

from workflow_sources import WORK

PEOPLE = """Astrid Sylvester Mille Lukas Johannes Sigrid Felix Karl Maja Josefine August Frantz Arthur Ella Benjamin Sofie Ida Ulrik Mathilde Valter Clara Amina Knud Tommy Mia Karoline Oliver Sylvia Leo Oskar Luca Katrin Alma Kirsten Viggo Gry Ines Eva Andrea Tobias Liv Louise Janus David Michael Victor Daniel Sofus Adam Agnes Brian Freja Susanne Grethe Solveig Alice Emma Jessica Amber Richard Anthony Ethan Sebastian Jacob Eric Pia Robert Nathan Emilie Frederik Rasmus Henrik Hannah Wilma Cecilia Karin Carlos Elias Ellen Thomas""".split()
PLACES = """Odense Viborg Kiel Aarhus Holstebro Kolding Ringsted Aalborg Skive Aarhus Roskilde Helsingør Lemvig Silkeborg Vejle Tønder Middelfart Svendborg Hillerød Struer Berlin Madrid London Oslo Helsinki Toronto Boston Lima Sydney Dublin Prague Lisbon Rome Vienna Tokyo York Cairo Bremen Hamburg Warsaw Seattle Bangkok Denver Zurich Melbourne Lund Valencia Bilbao Oakland Austin Nairobi Geneva Salzburg Milan Turin Krakow Riga Glasgow Malmö Chicago Aarhus Frankfurt Bremen Naples Edmonton Vancouver Cambridge Verona Pisa Palermo Sevilla Lyon Bordeaux Como Rotterdam Hanover Copenhagen Rotterdam Bern Stockholm""".split()
WORDS = """camera project boxes flight notebook lake garden logbook pencils chairs scissors coffee laptop glass door maple oak wheels bicycles helmets cards cables shoes ice cream paper chairs morning spring Thursday Monday afternoon umbrella train tunnel harbour budget tools shelves break report emergency numbers entries contracts station offices tables committee doctors paperwork weather meeting tickets blankets first final review keys meeting hall lobby form cream boxes letter report pencilled museum machines helmets forest visit studio workshop test samples orange brass fresh credit report board garden team tickets count total budget map reserve district payment order bags tent photos pencils ink list parts signals dust battery north summer water plan sensor lights yellow green blue rapid misty golden bucket yellow pink tent spare fresh silver purple pail plastic folding kettle soft cover bakery ferry plans notes""".split()
DANSK = """kamera møde tog tiden holdet kortet kopper papir valget torsdag mandag sort blå bog gammel stol liste forår sommer røde nye blyanter grøn pose rute værktøj vinduer regning kasse kaffe boller kort aftale høst gåtur lampe katalog rapport sal udstilling glas vinter hilsen kort rute bestilling noter træning bord gebyr brev besked tre cykler maskiner gule bilag budget forslag projekt torsdag bogen protokol ordre lokalet gæster bestyrelse skole udstyr pakker plade havn gården sidste uge lys fredag morgen gulv mødet kaffe brevet besøget møder sekretariatet program penne grønt gamle biler stolen hold mappe stationen lokaler kunde kvittering rejse billetter turen tekst sal oversigt plan beløb varer tilfældet antal busser regnvejr hilsen sommer skolen festival debat marked""".split()
HEADS = [
    ("Draft agenda", "Foreløbig dagsorden"),
    ("Shipping notes", "Følgeseddel"),
    ("Quarterly update", "Kvartalsrapport"),
    ("Team minutes", "Referat fra gruppen"),
    ("Proposal", "Forslag"),
    ("Weekly log", "Ugen der gik"),
    ("Errata", "Rettelser"),
    ("Work in progress", "Arbejdsnotat"),
    ("Inventory", "Lagerstatus"),
    ("Minutes of the meeting", "Mødereferat"),
    ("Application", "Ansøgning"),
    ("Site inspection", "Besigtigelse"),
    ("Address book", "Adressebog"),
    ("Appointments", "Aftaler"),
    ("For review", "Til gennemgang"),
    ("Print order", "Trykordre"),
    ("Archive", "Arkiv"),
    ("Spring bulletin", "Forårsbrev"),
    ("Field observations", "Observationer"),
    ("Registration", "Tilmelding"),
    ("Program", "Program"),
    ("Workshop notes", "Seminarnotat"),
    ("Mailing list", "Adresseliste"),
    ("Proposed changes", "Ændringsforslag"),
]


@lru_cache(maxsize=1)
def excerpts():
    rows = [json.loads(line) for line in (WORK / "passages.jsonl").read_text().splitlines()]
    random.Random(211).shuffle(rows)
    return rows


def vocab(rng, tokens, n):
    return rng.sample(list(dict.fromkeys(tokens)), n)


def sentence(rng, da):
    a, b, c = vocab(rng, DANSK if da else WORDS, 3)
    p, q = vocab(rng, PEOPLE, 2)
    where = rng.choice(PLACES)
    en = rng.choice(
        [
            f"Call {p} in {where} tomorrow morning.",
            f"Bring the {a} and check the {b} again.",
            f"The next workshop is in {where}.",
            f"{p} will speak with {q} at noon.",
            f"Please keep the {c} until Friday.",
            f"Ask {p} for a copy of the receipt.",
            f"The revised plan has been approved by {q}.",
        ]
    )
    dk = rng.choice(
        [
            f"Ring til {p} fra {where} i morgen.",
            f"{p} taler med {q} senere.",
            f"Næste seminar bliver i {where}.",
            "Vi holder fast i planen fra i går.",
            f"Modtaget fra {q} i mandags.",
            f"Spørg {p} om vi kan låne salen.",
            "Der kommer en ny besked på torsdag.",
        ]
    )
    return dk if da else en


def page(index, *, dev=False):
    rng = random.Random((90214211 if dev else 91282) + index)
    da = rng.randrange(2)
    title = rng.choice(HEADS)[da]
    a, b, c, d, e = vocab(rng, PLACES if index % 3 else PEOPLE, 5)
    who, other = vocab(rng, PEOPLE, 2)
    x, y, z = vocab(rng, DANSK if da else WORDS, 3)
    number = str(rng.randint(10000, 89999))
    item = rng.choice([f"{x} {y}", f"{y} {z}"])

    def lang(english, danish):
        return danish if da else english

    field = f"Reference: {number}"
    chunks = [
        [
            lang(f"Prepared by {who} for {other}", f"Udarbejdet af {who} for {other}"),
            lang(f"We have received the {item} from {a}.", f"Vi fik {item} fra {a}."),
            lang(f"Ask {b} about the changes in {c}.", f"Spørg {b} om rettelserne i {c}."),
            field,
            lang(f"Return: {a} via {d}", f"Retur: {a} via {d}"),
            lang(f"Copy to {e}", f"Kopi til {e}"),
        ],
        [
            f"{who}   /   {other}   /   {rng.randint(1992, 2028)}",
            field,
            f"1. {b}   {d}   {a}",
            f"2. {a}   {e}   {c}",
            lang(f"Notes about {item} and transport", f"Noter om {item} og transport"),
            sentence(rng, da),
        ],
        [
            lang(f"Dear {who},", f"Kære {who}"),
            lang(f"The trip from {a} to {b} is confirmed.", f"Vi rejser nu fra {a} til {b}."),
            lang(f"Please tell {c} about the {item} in {e}.", f"Fortæl {c} om {item} i {e}."),
            lang(
                f"We leave {a} early, returning via {d}.",
                f"Vi forlader {a} tidligt og kører via {d}.",
            ),
            field,
            lang(f"Best wishes, {other}", f"Venlig hilsen {other}"),
        ],
        [
            field,
            lang(f"Host: {a}", f"Vært: {a}"),
            lang(f"Guests: {b} and {e}", f"Gæster: {b} og {e}"),
            f"{rng.randint(9, 11)}.15    {c}    {item}",
            f"{rng.randint(12, 16)}.30    {d}    {z}",
            lang(f"Closing remarks by {a}", f"Afrunding ved {a}"),
        ],
        [
            f"{other}    {who}",
            lang(f"Ship to {d} before Monday", f"Sendes til {d} inden mandag"),
            f"   {a}     {b}     {rng.randint(1, 9)}",
            f"   {c}     {a}     {rng.randint(10, 80)}",
            f"   {e}     {item}",
            field,
        ],
        [
            f"{item.capitalize()}  ({who})",
            lang(f"The route via {a} was chosen by {b}.", f"Ruten via {a} er valgt af {b}."),
            lang(f"{c} and {e} were absent.", f"{c} og {e} deltog ikke."),
            field,
            lang(f"{d} will contact {a} next week.", f"{d} kontakter {a} i næste uge."),
            sentence(rng, da),
        ],
    ]
    blocks = rng.choice(chunks)
    source = None
    passage = []
    if index % 5 in (1, 2, 4):
        # Source documents and quoted passages are disjoint between splits.
        pool = corpora(dev)
        row = pool[index % len(pool)]
        source = (row["source"], row["doc"])
        passage = textwrap.wrap(row["text"], width=rng.randint(44, 63), break_long_words=False)
    else:
        passage = [sentence(rng, da) for _ in range(rng.randint(1, 3))]
    pos = rng.randrange(len(blocks) + 1)
    if index % 7 == 3:
        blocks = [*blocks[:2], *passage, *blocks[2:]]
    else:
        blocks[pos:pos] = ["", *passage, ""]
    if rng.random() < 0.5:
        blocks.insert(rng.randrange(1, len(blocks)), "")
    doc = "\n".join([title, "", *blocks]).rstrip()
    return dict(
        doc=doc,
        number=number,
        repeat=a,
        names=[b, c, d, e, who, other],
        phrase=item,
        title=title,
        source=source,
        passage=passage,
        geometry=[
            rng.randrange(1380, 1830),
            rng.randrange(780, 964),
            rng.randrange(4, 86),
            rng.randrange(6, 87),
        ],
        zoom=rng.choice([1, 2, 2, 3, 3, 4]),
        recent="",
        app="pad",
        collect_words=True,
    )


@lru_cache(maxsize=2)
def corpora(dev):
    return [r for r in excerpts() if (int(r["doc"][:5], 16) % 10 == 0) == dev]


def replace(doc, word, new, nth=0):
    matches = list(re.finditer(r"(?<!\w)" + re.escape(word) + r"(?!\w)", doc, re.I))
    if not matches or (not nth and len(matches) != 1) or nth > len(matches):
        return
    m = matches[max(0, nth - 1)]
    return doc[: m.start()] + new + doc[m.end() :]


def unique(doc, s):
    return replace(doc, s, "") is not None


def say(rng, en, da, lang, *, polite=True):
    text = rng.choice(da if lang == "da" else en)
    if polite and rng.random() < 0.45:
        prefix = (
            rng.choice(
                ["Hov, ", "Vent, ", "Vil du lige ", "Kan du ", "Øh, ", "Okay, ", "Nej, ", "Ah, "]
            )
            if lang == "da"
            else rng.choice(
                [
                    "Well, ",
                    "Oh, ",
                    "Please ",
                    "Could you ",
                    "Wait, ",
                    "Actually, ",
                    "No, ",
                    "Can you ",
                    "Hmm, ",
                ]
            )
        )
        text = prefix + text[0].lower() + text[1:]
    return text.rstrip(".") + rng.choice([".", ".", "", "?"])


def wording(rng, lang, x, y):
    return say(
        rng,
        [
            f"Change {x} to {y}",
            f"Where it says {x} write {y}",
            f"Replace {x} with {y}",
            f"Substitute {y} for {x}",
            f"Put {y} in place of {x}",
            f"Correct {x} to {y}",
            f"Use {y} instead of {x}",
            f"Make {x} read {y}",
            f"Change the text {x} into {y}",
            f"Switch {x} to {y}",
            f"Fix {x}, it should be {y}",
            f"Replace {x} by {y}, please",
            f"It should say {y}, not {x}",
            f"Edit {x} so it says {y}",
            f"I meant {y} when I said {x}",
            f"Turn {x} into {y}",
            f"Overwrite {x} with {y}",
            f"Swap {x} for {y}",
        ],
        [
            f"Ret {x} til {y}",
            f"Skift {x} til {y}",
            f"Erstat {x} med {y}",
            f"Brug {y} i stedet for {x}",
            f"Skriv {y} der hvor der står {x}",
            f"Skift {x} ud med {y}",
            f"Der skal stå {y} og ikke {x}",
            f"Ret lige {x} så der står {y}",
            f"Lav {x} om til {y}",
            f"Skriv {y} i stedet for {x}",
            f"Ændr {x} til {y}",
            f"Jeg mente {y} i stedet for {x}",
            f"Der står {x}, men det skal være {y}",
            f"Byt {x} ud med {y}",
            f"Udskift {x} med {y}",
            f"Ret lige {x} til {y}, tak",
        ],
        lang,
    )


def mark(rng, lang, x):
    return say(
        rng,
        [
            f"Select {x}",
            f"Highlight {x} for me",
            f"Select the text {x}",
            f"Highlight just {x}",
            f"Mark {x}",
            f"I want to edit {x}, select it",
            f"Leave {x} selected",
            f"Select only {x} please",
            f"Select the words {x}",
        ],
        [
            f"Markér {x}",
            f"Vælg lige {x}",
            f"Markér kun {x}",
            f"Vælg teksten {x}",
            f"Jeg vil rette {x}, markér det",
            f"Markér {x} for mig",
            f"Markér teksten {x}",
            f"Lad {x} stå markeret",
            f"Markér ordene {x}",
        ],
        lang,
    )


def ordinal(rng, lang, x, y, n):
    ordinal = ["", "first", "second"][n]
    nr = ["", "første", "anden"][n]
    return say(
        rng,
        [
            f"Change the {ordinal} {x} to {y}",
            f"Replace only the {ordinal} occurrence of {x} with {y}",
            f"The {ordinal} {x} should read {y}",
            f"Replace the {ordinal} {x}. It should be {y}",
            f"Where it says {x} for the {ordinal} time, use {y}",
            f"Make just the {ordinal} {x} into {y}",
        ],
        [
            f"Ret {nr} forekomst af {x} til {y}",
            f"Erstat {x} med {y} {nr} gang det står der",
            f"Ret kun det {('første' if n == 1 else 'andet')} {x} til {y}",
            f"Skift {nr} forekomst af {x} ud med {y}",
            f"Der skal stå {y} i stedet for {x} {nr} gang",
            f"Ret det {('første' if n == 1 else 'andet')} {x}. Der skal stå {y}",
        ],
        lang,
    )


def task(group, request, steps, expected, selection=None):
    return dict(
        group=group,
        request=request,
        steps=steps,
        expected=expected,
        selection=selection or "__empty_selection__",
    )


def training_tasks(spec, index):
    rng = random.Random(13730 + index)
    doc = spec["doc"]

    def language():
        return rng.choice(["da", "en"])

    unused = [s for s in dict.fromkeys(PEOPLE + PLACES) if s.casefold() not in doc.casefold()]
    rng.shuffle(unused)
    names = [s for s in spec["names"] if unique(doc, s)]
    # Include words from the source passage itself and unseen combinations of them.
    extras = [
        s for s in re.findall(r"\b[^\W\d_]{4,15}\b", " ".join(spec["passage"])) if unique(doc, s)
    ]
    rng.shuffle(extras)
    fields = names + list(dict.fromkeys(extras))[:4]
    for j, x in enumerate(fields):
        y = unused.pop() if x.istitle() else rng.choice([s for s in WORDS + DANSK if s not in doc])
        yield task("word", wording(rng, language(), x, y), ["@0 " + x, "=" + y], replace(doc, x, y))
        if j < 3 or x in extras[:2]:
            yield task("select", mark(rng, language(), x), ["@0 " + x], doc, x)
    x = spec["repeat"]
    if len(re.findall(r"\b" + x + r"\b", doc, re.I)) == 2:
        for i in [1, 2]:
            y = unused.pop()
            yield task(
                "ordinal",
                ordinal(rng, language(), x, y, i),
                [f"@{i} {x}", "=" + y],
                replace(doc, x, y, i),
            )
        yield task("ambiguous", wording(rng, language(), x, unused.pop()), ["?"], doc)
    x = spec["number"]
    y = str(rng.randint(90001, 99991))
    if unique(doc, x):
        request = say(
            rng,
            [
                f"Change the reference number to {y}",
                f"Set reference to {y}",
                f"Correct the reference to {y}",
                f"Update the reference number to {y}",
            ],
            [
                f"Ret referencenummeret til {y}",
                f"Brug {y} som reference",
                f"Skift referencen til {y}",
                f"Indsæt {y} som nyt referencenummer",
            ],
            language(),
        )
        yield task("reference", request, ["@0 " + x, "=" + y], replace(doc, x, y))
        yield task(
            "number", wording(rng, language(), x, y), ["@0 " + x, "=" + y], replace(doc, x, y)
        )
        yield task(
            "field select",
            rng.choice(
                [
                    "Select the reference number.",
                    "Markér referencenummeret.",
                    "Highlight the reference.",
                    "Vælg referencen.",
                ]
            ),
            ["@0 " + x],
            doc,
            x,
        )
    phrases = [spec["phrase"]]
    for line in spec["passage"]:
        options = re.findall(r"\b[^\W\d_]{3,13} [^\W\d_]{3,13}\b", line)
        if options:
            phrases.append(rng.choice(options))
            break
    for phrase in phrases:
        if not unique(doc, phrase):
            continue
        x = re.search(r"\b" + re.escape(phrase) + r"\b", doc, re.I)[0]
        y = " ".join(vocab(rng, rng.choice([WORDS, DANSK]), rng.choice([1, 2, 2, 3])))
        yield task("phrase select", mark(rng, language(), x), ["@0 " + x], doc, x)
        yield task(
            "phrase", wording(rng, language(), x, y), ["@0 " + x, "=" + y], replace(doc, x, y)
        )
    paragraphs = doc.splitlines()
    candidates = []
    for i, line in enumerate(paragraphs):
        if i == 0 or i == len(paragraphs) - 1 or not line or line != line.strip() or len(line) < 10:
            continue
        for match in re.finditer(r"\b[^\W\d_]{4,14}\b(?= [^ ])", line):
            if unique(doc, match[0]):
                candidates.append((i, match))
    if candidates:
        i, match = rng.choice(candidates)
        x = match[0]
        line = paragraphs[i]
        req = say(
            rng,
            [
                f"Select the line containing {x}",
                f"Highlight the whole line with {x}",
                f"Select the entire line where it says {x}",
                f"Mark the line with {x}",
            ],
            [
                f"Markér linjen med {x}",
                f"Vælg hele linjen hvor der står {x}",
                f"Markér den linje der indeholder {x}",
                f"Vælg hele linjen med {x}",
            ],
            language(),
        )
        yield task("line select", req, ["@0 " + x, "Home", "shift+End"], doc, line)
        req = say(
            rng,
            [
                f"Delete the line with {x}",
                f"Remove the entire line containing {x}",
                f"Get rid of the whole line with {x} including the line break",
            ],
            [
                f"Slet linjen med {x}",
                f"Fjern hele linjen hvor der står {x}",
                f"Tag linjen med {x} væk inklusive linjeskiftet",
            ],
            language(),
        )
        yield task(
            "line delete",
            req,
            ["@0 " + x, "Home", "shift+Down", "BackSpace"],
            "\n".join(paragraphs[:i] + paragraphs[i + 1 :]),
        )
        req = say(
            rng,
            [
                f"Split the paragraph after {x}",
                f"Put a line break after {x}",
                f"Start a new paragraph right after {x}",
                f"Break the line after {x}",
            ],
            [
                f"Del afsnittet efter {x}",
                f"Sæt et linjeskift efter {x}",
                f"Start et nyt afsnit lige efter {x}",
                f"Del linjen efter {x}",
            ],
            language(),
        )
        yield task(
            "split",
            req,
            ["@0 " + x, "Right", "Delete", "Return"],
            doc.replace(line, line[: match.end()] + "\n" + line[match.end() + 1 :], 1),
        )
    if len(names) >= 2:
        for mode in ("pair", "field"):
            one, two = rng.sample(names, 2)
            a, b = unused.pop(), unused.pop()
            lang = language()
            first = wording(rng, lang, one, a)
            second = wording(rng, lang, two, b)
            if mode == "field":
                two = spec["number"]
                b = str(rng.randint(10011, 99991))
                second = (
                    rng.choice([f"Set the reference number to {b}", f"Change the reference to {b}"])
                    if lang == "en"
                    else rng.choice([f"Skift referencenummeret til {b}", f"Ret referencen til {b}"])
                )
            link = (
                rng.choice([". ", " and ", ". Then ", ", then "])
                if lang == "en"
                else rng.choice([". ", " og ", ". Bagefter ", ", og så "])
            )
            request = first.rstrip("?.") + link + second[0].lower() + second[1:]
            expected = replace(replace(doc, one, a), two, b)
            if expected:
                yield task(
                    "two edits", request, ["@0 " + one, "=" + a, "@0 " + two, "=" + b], expected
                )
    missing = unused.pop()
    yield task("missing", wording(rng, language(), missing, unused.pop()), ["?"], doc)
    yield task(
        "cancel",
        rng.choice(
            [
                "Never mind. Do nothing.",
                "Lad det stå som det er.",
                "No, leave everything unchanged.",
                "Stop, lad være med at rette noget.",
                "Cancel that request.",
                "Afbryd, tak.",
            ]
        ),
        ["."],
        doc,
    )
