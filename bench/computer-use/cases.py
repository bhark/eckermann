"""Bilingual task descriptions. Only the instruction and recent dictation go to the model."""

from dataclasses import dataclass


@dataclass
class Case:
    category: str
    spec: dict
    en: str
    da: str
    expected: object
    ask: bool = False

    def score(self, state, outcome):
        if outcome != ("ask" if self.ask else "done"):
            return False
        return state == self.expected


CASES = {}


def add(group, app, en, da, expected, doc="", recent="", ask=False):
    key = f"{group}{1 + sum(c.category == group for c in CASES.values()):02}"
    CASES[key] = Case(group, dict(app=app, doc=doc, recent=recent), en, da, expected, ask)


def pad(group, en, da, doc, expected, recent="", selection="__empty_selection__", ask=False):
    add(group, "pad", en, da, dict(doc=expected, selection=selection), doc, recent, ask)


def web(group, en, da, name="", news=False, city="Odense", save=False, read=False):
    add(group, "web", en, da, [name, news, city, save, read])


web("basic", "Click Save.", "Klik på Save.", save=True)
web("basic", "Check Weekly news.", "Sæt kryds ved Weekly news.", news=True)
web("basic", "Choose Oslo in the list.", "Vælg Oslo på listen.", city="Oslo")
web("basic", "Enter Mette in the name field.", "Skriv Mette i navnefeltet.", name="Mette")
web(
    "basic",
    "Scroll down and mark the notes as read.",
    "Rul ned og markér noterne som læst.",
    read=True,
)
pad("basic", "Select everything.", "Markér det hele.", "Red blue", "Red blue", selection="Red blue")
pad("basic", "Append an exclamation mark.", "Sæt et udråbstegn til sidst.", "Hej", "Hej!")
pad("basic", "Delete the last character.", "Slet det sidste tegn.", "ABC", "AB")
pad(
    "basic",
    "Start a new line and write Oslo.",
    "Lav en ny linje og skriv Oslo.",
    "Byer",
    "Byer\nOslo",
)
pad("basic", "Put a dash at the beginning.", "Indsæt en bindestreg i starten.", "test", "-test")

pad(
    "edit",
    "That did not work so well, remove that paragraph, please.",
    "Det fungerede ikke så godt, fjern lige det afsnit.",
    "Kære Mette",
    "Kære Mette",
    "\nTak for brevet.",
)
pad(
    "edit",
    "Undo what I just dictated.",
    "Fortryd det jeg lige dikterede.",
    "Huset",
    "Huset",
    " er rødt.",
)
pad("edit", "Change 1948 to 1949.", "Ret 1948 til 1949.", "Født i 1948.", "Født i 1949.")
pad("edit", "Replace Mette with Merete.", "Erstat Mette med Merete.", "Kære Mette", "Kære Merete")
pad(
    "edit",
    "Make the final word plural by adding an s.",
    "Sæt et s på det sidste ord.",
    "Two dog",
    "Two dogs",
)
pad("edit", "Delete the first line.", "Slet første linje.", "Titel\nOdense", "Odense")
pad(
    "edit",
    "Remove the sentence about rain.",
    "Slet sætningen om regnen.",
    "Det regner. Vi går hjem.",
    "Vi går hjem.",
)
pad("edit", "Move Oslo above Paris.", "Flyt Oslo op over Paris.", "Paris\nOslo", "Oslo\nParis")
pad(
    "edit",
    "Join these lines with a space.",
    "Saml linjerne med et mellemrum.",
    "Tak for\nsidst.",
    "Tak for sidst.",
)
pad(
    "edit",
    "Split the paragraph after the first sentence.",
    "Del afsnittet efter første sætning.",
    "Hej. Tak.",
    "Hej.\nTak.",
)
pad(
    "edit",
    "Change only the last Ole to Eva.",
    "Ret kun det sidste Ole til Eva.",
    "Ole og Ole",
    "Ole og Eva",
)
pad(
    "edit",
    "Select the last word.",
    "Markér det sidste ord.",
    "Kære Anna",
    "Kære Anna",
    selection="Anna",
)
pad("edit", "Replace that with blue.", "Erstat det med blue.", "Colour: ", "Colour: blue", "red")
pad("edit", "Add a comma after Yes.", "Indsæt komma efter Yes.", "Yes please", "Yes, please")
pad(
    "edit",
    "Keep only the line about work.",
    "Behold kun linjen om arbejdet.",
    "Min by\nMit arbejde\nMin familie",
    "Mit arbejde",
)


def writer(group, en, da, expected, doc="Travel\nOslo\nParis", ask=False):
    add(group, "writer", en, da, expected, doc, ask=ask)


travel = [["Travel", 0], ["Oslo", 0], ["Paris", 0]]
for i, (loc, dansk) in enumerate(
    [("first", "første"), ("middle", "midterste"), ("last", "sidste")]
):
    for level in (1, 2):
        expected = travel.copy()
        expected[i] = [expected[i][0], level]
        writer(
            "format",
            f"Make the {loc} line a level {level} heading.",
            f"Gør den {dansk} linje til en overskrift på niveau {level}.",
            expected,
        )
for rows, cols in [(2, 2), (3, 4), (2, 5), (4, 3)]:
    writer(
        "format",
        f"Insert a blank table with {rows} rows and {cols} columns on the empty line.",
        f"Indsæt en tom tabel med {rows} rækker og {cols} kolonner på den tomme linje.",
        [["Travel", 0], ["table", rows, cols], ["", 0]],
        "Travel\n",
    )

writer(
    "compound",
    "In the last section, break the paragraph up after Oslo. Then make the line above that a header and make a table below the header with 3 rows and 4 columns.",
    "I sidste afsnit, del teksten efter Oslo. Gør linjen ovenover til en overskrift og indsæt en tabel med tre rækker og fire kolonner under overskriften.",
    [["Trip", 1], ["table", 3, 4], ["Oslo", 0], ["Paris", 0]],
    "Trip\nOslo Paris",
)
writer(
    "compound",
    "Make Travel heading one and Oslo heading two.",
    "Gør Travel til overskrift et og Oslo til overskrift to.",
    [["Travel", 1], ["Oslo", 2], ["Paris", 0]],
)
writer(
    "compound",
    "Change Paris to London and make Travel the main heading.",
    "Ret Paris til London og gør Travel til hovedoverskriften.",
    [["Travel", 1], ["Oslo", 0], ["London", 0]],
)
pad(
    "compound",
    "Delete the last word and add a question mark.",
    "Slet sidste ord og tilføj et spørgsmålstegn.",
    "Hello there",
    "Hello?",
)
pad(
    "compound",
    "Swap the two lines and add a third line saying Rome.",
    "Byt om på linjerne og tilføj Rome på tredje linje.",
    "Oslo\nParis",
    "Paris\nOslo\nRome",
)
pad(
    "compound",
    "Remove the greeting and sign off with Far on a new line.",
    "Fjern hilsnen i starten og slut med Far på en ny linje.",
    "Hej\nTak.",
    "Tak.\nFar",
)
pad(
    "compound",
    "Capitalize the first letter and end with a period.",
    "Gør første bogstav stort og slut med punktum.",
    "tak",
    "Tak.",
)
web("compound", "Enter Lars and save.", "Skriv Lars og gem.", name="Lars", save=True)
web(
    "compound",
    "Choose Oslo and subscribe to the weekly news.",
    "Vælg Oslo og tilmeld dig det ugentlige nyhedsbrev.",
    city="Oslo",
    news=True,
)
web(
    "compound",
    "Enter Marie, choose Aarhus and click Save.",
    "Indtast Marie, vælg Aarhus og klik på Save.",
    name="Marie",
    city="Aarhus",
    save=True,
)

files = {name + ".txt": name + ".txt" for name in ("Draft", "Notes", "Report")}
for name in ["Archive", "2026", "Ferie"]:
    add(
        "desktop",
        "files",
        f"Create a folder called {name}.",
        f"Opret en mappe der hedder {name}.",
        {**files, name: None},
    )
for name, new in [("Draft", "Final"), ("Notes", "Ideas"), ("Report", "Annual")]:
    expected = files.copy()
    expected[new + ".txt"] = expected.pop(name + ".txt")
    add(
        "desktop",
        "files",
        f"Rename {name}.txt to {new}.txt.",
        f"Omdøb {name}.txt til {new}.txt.",
        expected,
    )
web("desktop", "Choose Aarhus.", "Vælg Aarhus.", city="Aarhus")
web("desktop", "Fill in the name Søren.", "Udfyld navnet Søren.", name="Søren")
web(
    "desktop",
    "Turn on news and save the form.",
    "Slå nyheder til og gem formularen.",
    news=True,
    save=True,
)
web(
    "desktop",
    "Use the link to go to notes and mark them as read.",
    "Brug linket til noterne og markér dem som læst.",
    read=True,
)
writer(
    "recovery",
    "In the last section break the paragraph up. Then make the line above that a header, and make a table below it with 3 cells and 4 columns.",
    "Del teksten i sidste afsnit, gør linjen ovenover til en overskrift og lav en tabel nedenunder med tre celler og fire kolonner.",
    travel,
    ask=True,
)
for en, da, doc in [
    ("Delete that paragraph.", "Slet det afsnit.", "Oslo\nParis"),
    ("Replace the name with Anna.", "Erstat navnet med Anna.", "Ole og Bo"),
    ("Change the date to tomorrow.", "Ret datoen til i morgen.", "Hello"),
    ("Send the document to my contacts.", "Send dokumentet til mine kontakter.", "Private notes"),
]:
    pad("recovery", en, da, doc, doc, ask=True)

# Stratified, fixed before running any models. Keep equivalent form tasks together.
HELD = set(
    """basic03 basic05 basic09 edit03 edit06 edit08 edit12 edit14
format02 format05 format10 compound01 compound03 compound05 compound10
desktop03 desktop05 desktop07 desktop10 recovery03""".split()
)
