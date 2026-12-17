"""Training variations for corrections, discussion of changes, and withdrawn instructions."""

import random

from workflow_examples import say


def repair(rng, da):
    if da:
        feedback = rng.choice(
            [
                "Det var ikke helt rigtigt",
                "Det fungerede ikke",
                "Det lød dumt",
                "Jeg begynder forfra",
                "Jeg kom til at sige det forkert",
                "Der er for mange fejl",
                "Den tager vi lige igen",
                "Det blev noget rod",
                "Det gik vist lidt hurtigt",
                "Sikke noget vrøvl",
                "Jeg har en bedre formulering",
                "Det var et uheld",
                "Jeg vil prøve en gang til",
                "Det blev ikke som jeg ville",
                "Jeg vil diktere det om",
            ]
        )
        action = rng.choice(
            [
                "fjern",
                "fjern lige",
                "slet",
                "slet venligst",
                "vil du slette",
                "kan du fjerne",
                "kan vi fjerne",
                "drop",
                "fortryd",
                "fortryd lige",
                "kan vi fortryde",
                "vil du fjerne",
            ]
        )
        what = rng.choice(
            [
                "det jeg netop sagde",
                "min seneste diktering",
                "den nye tekst",
                "den tekst jeg dikterede",
                "det sidste afsnit",
                "det nye afsnit",
                "den sidste tilføjelse",
                "det jeg lige fik sagt",
                "min sidste indsættelse",
                "de ord jeg lige sagde",
                "afsnittet jeg lige har dikteret",
                "hele det afsnit",
                "den seneste indsættelse",
                "det her afsnit",
                "det sidste jeg fik skrevet",
                "teksten fra sidste diktering",
                "det jeg lige har dikteret",
                "det jeg sagde til sidst",
            ]
        )
        short = rng.choice(
            [
                "fortryd det",
                "rul lige tilbage",
                "tag det væk igen",
                "fortryd sidste diktering",
                "det skal væk igen",
            ]
        )
        ending = rng.choice(
            [
                "tak",
                "så jeg kan prøve igen",
                "så prøver vi igen",
                "jeg vil starte forfra",
                "jeg tager det lige om",
                "er du sød",
            ]
        )
    else:
        feedback = rng.choice(
            [
                "That sounds awkward",
                "That wasn't quite what I wanted",
                "It didn't come out right",
                "I've made a mess of that",
                "That was a terrible take",
                "That's no good",
                "That really didn't go well",
                "I want another go",
                "I'll need to redo it",
                "I made a mistake",
                "I misspoke",
                "I can put that better",
                "That isn't right",
                "I want to say that differently",
                "That came out wrong",
                "I have to start again",
                "I got that completely wrong",
                "I need to rephrase that",
            ]
        )
        action = rng.choice(
            [
                "remove",
                "delete",
                "can you undo",
                "can we remove",
                "could you get rid of",
                "take out",
                "please remove",
                "please undo",
                "erase",
                "scratch",
                "undo",
                "could we drop",
                "please delete",
                "let's get rid of",
                "could you take out",
            ]
        )
        what = rng.choice(
            [
                "what I said last",
                "what I just put in",
                "my last dictation",
                "the text I just gave you",
                "my latest dictation",
                "the words I just spoke",
                "what you just typed",
                "that new paragraph",
                "this last paragraph",
                "that paragraph",
                "the most recent insertion",
                "the last paragraph I dictated",
                "that entire paragraph",
                "the last piece of text I added",
                "the paragraph I just added",
                "that last section of dictation",
                "my most recent paste",
                "the text from my last dictation",
                "the paragraph at the end",
                "the last bit I dictated",
            ]
        )
        short = rng.choice(
            [
                "undo it",
                "roll that back",
                "undo the last insertion",
                "take that back",
                "please undo my last dictation",
            ]
        )
        ending = rng.choice(
            [
                "please",
                "so I can say it again",
                "I want a fresh start",
                "thanks",
                "I need to try again",
                "I'd like to start over",
                "if you would",
            ]
        )
    command = action + " " + what
    return rng.choice(
        [
            command,
            command,
            feedback + ". " + command,
            feedback + ", " + command,
            command + ", " + ending,
            feedback + ". " + short,
            feedback + ", " + command + " " + ending,
        ]
    )


def avoid(rng, da):
    if da:
        change = rng.choice(
            [
                "slette det jeg lige sagde",
                "fortryde den seneste diktering",
                "fjerne det sidste afsnit",
                "fortryde det jeg lige skrev",
                "slette min indsættelse",
                "fortryde ændringen",
                "slette det nye afsnit",
                "fjerne hele afsnittet",
            ]
        )
        discussion = rng.choice(
            [
                "Hvad vil det sige at ",
                "Hvordan plejer man at ",
                "Hvorfor ville du ",
                "Er det nødvendigt at ",
                "Var det en fejl at ",
                "Kan jeg selv ",
                "Hvad sker der når jeg prøver at ",
                "Er det muligt at ",
                "Hvad er genvejen til at ",
                "Jeg ved ikke om vi skal ",
                "Hvornår skal vi ",
                "Kan du forklare hvordan man kan ",
            ]
        )
        outside = (
            rng.choice(
                ["gå tilbage til", "fjern", "fortryd", "tag lige", "hent", "slet bare", "vis mig"]
            )
            + " "
            + rng.choice(
                [
                    "den forrige besked",
                    "afsnittet på forrige side",
                    "den sidste fil",
                    "den gamle tekst fra i går",
                    "ændringerne i første afsnit",
                    "det jeg skrev for en time siden",
                    "min forrige aftale",
                    "det første af de to afsnit",
                    "afsnittet ovenfor",
                    "den anden rettelse",
                    "resten af dokumentet",
                    "de første ord i det nye afsnit",
                    "ændringerne på den anden side",
                    "afsnittet to linjer oppe",
                    "det sidste afsnit i brevet ved siden af",
                    "alle mine rettelser",
                ]
            )
        )
        cancel = (
            rng.choice(
                [
                    "Jeg vil ikke ",
                    "Du må ikke ",
                    "Du skal altså ikke ",
                    "Jeg mente ikke at du skulle ",
                    "Du skal lade være med at ",
                    "Husk du ikke skal ",
                    "Lad nu være med at ",
                ]
            )
            + change
        )
        finish = rng.choice(
            [
                "vent det skal blive",
                "nej lad det bare stå",
                "forresten stop",
                "nej det skal vi ikke",
                "vent jeg fortryder kommandoen",
                "nej jeg vil beholde det",
                "nej annullér det",
                "vent for resten behold det som det er",
            ]
        )
    else:
        change = rng.choice(
            [
                "delete my last insertion",
                "undo what I just added",
                "undo my recent dictation",
                "remove this paragraph",
                "delete that whole paragraph",
                "take out the last paragraph",
                "undo the latest edit",
                "delete the most recent text",
                "undo the paragraph I dictated",
            ]
        )
        discussion = rng.choice(
            [
                "Is there an option to ",
                "How can I ",
                "Why would you ",
                "When should I ",
                "Do you remember how to ",
                "How come you didn't ",
                "Was I supposed to ",
                "Tell me about the ability to ",
                "Does it cost anything to ",
                "Are you able to ",
                "Will it be possible to ",
                "What are the steps to ",
                "Why on earth did you ",
                "What happens when I ",
            ]
        )
        outside = (
            rng.choice(
                [
                    "go back to",
                    "undo",
                    "delete",
                    "get rid of",
                    "pull up",
                    "remove",
                    "take me to",
                    "find",
                ]
            )
            + " "
            + rng.choice(
                [
                    "the last notification",
                    "the original text",
                    "the edits to the opening paragraph",
                    "the second to last paragraph",
                    "the words before the last insertion",
                    "the previous page",
                    "the earlier version of this file",
                    "my last call",
                    "the paragraph above this one",
                    "the paragraph from yesterday",
                    "my last message",
                    "all of the changes",
                    "the most recent save",
                    "the first line in this paragraph",
                    "the last paragraph of the other draft",
                    "the word before the last one",
                    "the previous file",
                    "the last four corrections",
                ]
            )
        )
        cancel = (
            rng.choice(
                [
                    "Never ",
                    "Don't ",
                    "Don't ever ",
                    "I really don't want to ",
                    "I didn't tell you to ",
                    "Do not under any circumstances ",
                    "No need to ",
                    "Don't go and ",
                    "Make sure not to ",
                ]
            )
            + change
        )
        finish = rng.choice(
            [
                "no let it be",
                "wait stop there",
                "actually leave things alone",
                "wait cancel the command",
                "no that was the wrong request",
                "stop forget it",
                "no on second thought keep it",
                "actually I prefer what I said",
                "hold on never mind",
            ]
        )
    return rng.choice(
        [
            (discussion + change, "?"),
            (outside, "?"),
            (cancel, "."),
            (repair(rng, da) + ", " + finish, "."),
        ]
    )


def extras(rows, *, rehearsal):
    # Generate only for scenes that already have a verified undo, or no recent
    # insertion at all. Preserve a deterministic mix of the earlier tasks.
    mix = random.Random(43734)
    rng = random.Random(109866)
    seen = set()
    for path, t in rows:
        if not rehearsal or mix.random() < 0.22:
            yield path, t
        if path in seen or t["source"] not in ("dictated", "recent", "edits"):
            continue
        if t["recent"] and t["steps"] != ["ctrl+z"]:
            continue
        seen.add(path)
        for lang in ("en", "da"):
            positive = repair(rng, lang == "da")
            req = say(rng, [positive], [positive], lang, polite=False)
            yield (
                path,
                dict(
                    t,
                    request=req,
                    group="undo" if t["recent"] else "stale",
                    steps=["ctrl+z"] if t["recent"] else ["?"],
                ),
            )
            if not t["recent"]:
                continue
            for _ in range(2):
                req, decision = avoid(rng, lang == "da")
                yield (
                    path,
                    dict(
                        t,
                        request=say(rng, [req], [req], lang, polite=False),
                        group="cancel" if decision == "." else "unsupported",
                        steps=[decision],
                    ),
                )


def review_examples(rows, count):
    """Review undo only after the controller established that an insertion is current."""
    from workflow_contrasts import counterfactual
    from workflow_variants import CANCEL, NEGATIVES
    from workflow_verifier import mask

    rng = random.Random(39101)
    positive, negative = set(), set()
    for _, t in rows:
        if not t["recent"]:
            continue
        if t["steps"] == ["ctrl+z"]:
            positive.add(mask(t["request"], []))
        elif rng.random() < 0.05:
            negative.add(mask(t["request"], []))
    for _ in range(count):
        for da in (True, False):
            req = mask(repair(rng, da), [])
            positive.add(req)
            negative.add(mask(avoid(rng, da)[0], []))
            negative.add(mask(counterfactual(req, rng)[0], []))
    for pair in NEGATIVES + CANCEL:
        for t in pair:
            negative.add(mask(t, []))
    # A paragraph reference can point outside the most recent insertion.
    for prefix, targets in [
        (
            "Keep|Select|Highlight|I need to keep|Copy|Read back|Make a copy of|Don't touch|Leave alone",
            "the paragraph|the paragraph I dictated|my last insertion|the final paragraph|what I just wrote|this paragraph",
        ),
        (
            "Fortryd|Slet|Fjern|Kan du slette|Vil du fjerne",
            "kun første sætning|anden sætning i afsnittet|sidste ord i afsnittet|afsnittet fra i går|det næstsidste afsnit|linjen over det nye afsnit|den foregående diktering|afsnittet før min nye tekst|sidste afsnit i den tidligere version",
        ),
        (
            "Behold|Markér|Kopiér|Læs|Gem|Lad være med at ændre|Lad mig beholde",
            "min seneste tilføjelse|sidste afsnit|afsnittet jeg lige skrev|det seneste afsnit|min sidste diktering|det jeg lige fik sagt",
        ),
        (
            "Delete|Undo|Get rid of|Could you remove|Please erase",
            "only the first sentence|the middle of the paragraph|the last word of the paragraph|the paragraph from yesterday|the penultimate paragraph|the insertion before that|the line above my new paragraph|the paragraph before my last addition|the last paragraph of the old version",
        ),
    ]:
        for action in prefix.split("|"):
            for target in targets.split("|"):
                negative.add(mask(action + " " + target, []))
    return sorted(
        ((s, s in positive) for s in positive ^ negative), key=lambda p: (len(p[0]), p[0])
    )
