"""Build a compact labeled support set with a frozen multilingual encoder on CPU."""

import argparse
import os
import random
import time
from collections import Counter, defaultdict

import numpy as np

from workflow_contrasts import counterfactual, outside, ungrounded
from workflow_data import records
from workflow_sources import WORK
from workflow_verifier import Encoder, mask, shape


def support(pages, recent, rich, cap, dictated=0, sections=0, paraphrases=False):
    rng = random.Random(9211)
    groups = defaultdict(set)
    data = records(
        pages,
        recent,
        rich,
        refreshed=True,
        augment=True,
        dictated=dictated,
        sections=sections,
        paraphrases=paraphrases,
    )
    for _, row in data:
        steps = row["steps"]
        req = row["request"]
        label = shape(steps)
        text = mask(req, steps)
        groups[label].add(text)
        if label not in ("?", ".") and rng.random() < 0.45:
            altered, expected = counterfactual(text, rng)
            groups[shape(expected)].add(altered[0].lower() + altered[1:])
            if steps[0].startswith("@"):
                groups["?"].add(ungrounded(rng, "Oslo"))
                if "Paris" in text and "Oslo" in text:
                    reversed_text = (
                        text.replace("Paris", "_").replace("Oslo", "Paris").replace("_", "Oslo")
                    )
                    groups["?"].add(reversed_text)
    groups["?"].update(t.casefold() for t in outside())
    data = []
    for label, values in sorted(groups.items()):
        if label in ("?", "."):
            limit = cap * 5
        else:
            limit = cap
        items = sorted(values)
        data.extend((s, label) for s in rng.sample(items, min(len(items), limit)))
    seen = Counter(t.casefold() for t, label in data)
    return sorted(
        ((s, label) for s, label in data if seen[s.casefold()] == 1), key=lambda p: len(p[0])
    )


def main(args):
    start = time.monotonic()
    data = support(
        args.pages,
        args.recent,
        args.rich,
        args.cap,
        args.dictated,
        args.sections,
        args.paraphrases,
    )
    classes = sorted({label for _, label in data})
    labels = np.array([classes.index(label) for _, label in data], np.int16)
    print(
        "bank",
        len(data),
        "classes",
        len(classes),
        "setup",
        round(time.monotonic() - start, 1),
        flush=True,
    )
    embed = Encoder(args.threads)

    def encode(bank):
        vectors = []
        for i in range(0, len(bank), args.batch):
            vectors.append(embed([t for t, _ in bank[i : i + args.batch]]).astype(np.float16))
            if i % (args.batch * 50) == 0:
                print(i, round(time.monotonic() - start, 1), flush=True)
        return np.concatenate(vectors)

    arrays = dict(classes=np.array(classes), labels=labels, vectors=encode(data))
    if args.repairs:
        from workflow_repairs import review_examples

        if not (args.recent or args.dictated):
            raise ValueError("Provide recent insertions for the undo check")
        recent = records(
            0,
            args.recent,
            0,
            refreshed=True,
            augment=True,
            dictated=args.dictated,
            paraphrases=args.paraphrases,
        )
        bank = review_examples(recent, 2200)
        arrays.update(undo=encode(bank), positive=np.array([p for _, p in bank]))
        print("undo", len(bank), "positive", int(arrays["positive"].sum()))
    dest = WORK / (args.name + ".npz")
    tmp = dest.with_suffix(".tmp")
    with tmp.open("wb") as file:
        np.savez(file, **arrays)
    tmp.replace(dest)
    print("exported", len(labels), dest.stat().st_size, "bytes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages", type=int, default=2100)
    p.add_argument("--repairs", action="store_true")
    p.add_argument("--paraphrases", action="store_true")
    p.add_argument("--sections", type=int, default=0)
    p.add_argument("--recent", type=int, default=1200)
    p.add_argument("--rich", type=int, default=1200)
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--dictated", type=int, default=0)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--cap", type=int, default=1500)
    p.add_argument("--name", default="support")
    a = p.parse_args()
    if not a.name.replace("-", "").isalnum() or min(a.threads, a.batch, a.cap) < 1:
        p.error("Expected simple name and positive sizes")
    os.umask(0o077)
    main(a)
