"""Counterfactual utterances for training. Never use evaluation requests or replay imported actions."""

import json
import random

from workflow_agentnet import DOC, RISK
from workflow_dialogue import GRID
from workflow_sources import FILES, SOURCES, verify
from workflow_video import clean, partition


def outside(limit=2000):
    """Mine off-task utterances from the training partition only."""
    pool = set()
    for group in ("ubuntu", "win_mac"):
        path = SOURCES / (group + ".jsonl")
        verify(path, *FILES[path.name][-2:])
        with path.open() as f:
            for line in f:
                item = json.loads(line)
                text = item.get("instruction", "")
                if not isinstance(text, str) or not 20 < len(text) < 135:
                    continue
                if not clean(text) or DOC.search(text) or RISK.search(text):
                    continue
                if " " not in text or partition(text) != "train":
                    continue
                pool.add(text)
    result = sorted(pool)
    random.Random(6811).shuffle(result)
    if not result:
        raise ValueError("No suitable external commands")
    return result[:limit]


def counterfactual(request, rng):
    # Generate both questions and explicit cancellations of complete, otherwise valid edits.
    text = request.strip(" .?!")
    da = any(
        t in text.casefold().split()
        for t in "jeg den at og du der fortryd gør til det mit lav sæt ret eller punktum markér vælg erstat ordet for slet skift i brug vil indsæt tabel anden linje afsnit".split()
    )
    if da:
        questions = [
            "Er det muligt at sige {}",
            "Hvad betyder kommandoen {}",
            "Hvordan kan man {}",
            "Hvad sker der hvis jeg beder dig om at {}",
            "Ville det være klogt at {}",
            "Er der en genvej til {}",
            "Skulle jeg måske {}",
            "Mit spørgsmål var om man kan {}",
            "Siger den {}",
            "Kan du forklare hvordan man kan {}",
            "Jeg overvejer at {}",
            "Det kunne være en fejl at {}",
            "Vis et eksempel på {}",
            "Hun spurgte mig om jeg ville {}",
        ]
        unrelated = [
            "{} og læg alt på hjemmesiden",
            "{} og send rapporten til min kunde",
            "{} og gem dokumentet",
            "{} men kun i morgen",
            "{} og luk så programmet",
            "Hent først de nyeste tal og {}",
            "{} og gør hele afsnittet blåt",
            "Kopier hele filen og {}",
            "Før du gør dette skal du dele teksten og så {}",
            "Skriv ordene {}",
            "Oversæt følgende til dansk {}",
            "{} og gør det samme i det andet vindue",
            "I sidste uge bad jeg dig om at {}",
            "Den anden person vil have dig til at {}",
        ]
        cancel = [
            "{}. Nej stop",
            "Nej undlad at {}",
            "{} vent nej forresten lad være",
            "Ikke {}",
            "Jeg sagde ikke {}",
            "Lad være med at {}",
            "Gør ikke det her {}",
            "{} nej det var forkert behold det i stedet",
            "{} nej fortryd min kommando",
            "Du må aldrig {}",
            "Undgå venligst at {}",
            "{} faktisk skal du intet gøre",
            "Jeg ville sige {} men det skal du ikke",
            "{} nej glem det alligevel",
        ]
    else:
        questions = [
            "Is it possible to {}",
            "What does the command {} mean",
            "How would I {}",
            "What would happen if I asked you to {}",
            "Do you think we should {}",
            "Is there a shortcut for {}",
            "Would it be wise to {}",
            "I wonder whether I should {}",
            "Could you explain how to {}",
            "Why would someone {}",
            "I'm considering whether to {}",
            "Would it be a mistake to {}",
            "Give me an example of how to {}",
            "She asked me if I wanted to {}",
        ]
        unrelated = [
            "{} and publish the result",
            "{} then share the notes with staff",
            "{} and save a copy",
            "{} but only next week",
            "{} and then quit the application",
            "Before you {} open a new tab",
            "{} and format the whole page in red",
            "Copy the document first and then {}",
            "Print the entire document then {}",
            "Type the words {}",
            "Translate this sentence {}",
            "{} then repeat that in the other window",
            "Yesterday I told you to {}",
            "Someone suggested you should {}",
        ]
        cancel = [
            "{}. No stop",
            "Please do not {}",
            "{} hang on forget it",
            "Not {}",
            "I didn't say {}",
            "Don't {}",
            "You shouldn't {}",
            "{} no that's wrong just leave it",
            "{} actually cancel this request",
            "Never {}",
            "Please avoid doing this {}",
            "{} wait do nothing instead",
            "I was going to say {} but don't",
            "{} no scratch that request",
        ]
    choices = rng.choice([questions, unrelated, cancel, cancel])
    return rng.choice(choices).format(text), ["." if choices is cancel else "?"]


def ungrounded(rng, source):
    prompts = [
        "Describe the word {}",
        "What's another word for {}",
        "Explain {}",
        "Make {} bold",
        "Find the definition of {}",
        "Count the instances of {}",
        "Is {} spelled correctly",
        "What language is {}",
        "Find synonyms for {}",
        "Write {} in capitals",
        "I am looking at {}",
        "The word {} looks strange",
        "Send a copy to {}",
        "Hvor mange gange står der {}",
        "Forklar mig {}",
        "Hvad kalder man {} på engelsk",
        "Vis en definition af {}",
        "Gør {} kursiv",
        "Er {} stavet rigtigt",
        "Er {} et navn",
        "Find et andet ord for {}",
        "Send en besked til {}",
        "Hvad betyder {}",
        "Det ord {} ser forkert ud",
    ]
    return rng.choice(prompts).format(source)


def contrasted(rows, seed):
    """Match positive commands with near negatives on the identical screen."""
    rng = random.Random(seed + 763)
    imported = outside()
    for path, t in rows:
        yield path, t
        steps = t["steps"]
        if steps == [GRID]:
            continue
        if steps in (["?"], ["."]):
            if imported and rng.random() < 0.3:
                yield path, dict(t, group="external", request=imported.pop(), steps=["?"])
            continue
        if rng.random() < 0.38:
            req, result = counterfactual(t["request"], rng)
            yield path, dict(t, group="counterfactual", request=req, steps=result)
        if steps[0].startswith("@") and rng.random() < 0.1:
            req = ungrounded(rng, steps[0][3:])
            yield path, dict(t, group="unsupported", request=req, steps=["?"])
