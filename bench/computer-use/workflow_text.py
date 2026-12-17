"""Extract small, distinct Danish passages from public CC0 subcollections."""

import hashlib
import json
import os
import re
import unicodedata

from workflow_sources import FILES, SOURCES, WORK, verify


def passages(text):
    text = unicodedata.normalize("NFC", text)
    # Discard URLs, addresses, identifiers and unusual control or markup text.
    for block in re.split(r"\n\s*\n", text):
        block = " ".join(block.split())
        for part in re.split(r"(?<=[.!?])\s+(?=[A-ZÆØÅ])", block):
            if not (65 <= len(part) <= 240 and part[0].isalpha() and part[-1] in ".?!"):
                continue
            if re.search(
                r"[<>@/\\{}\[\]]|www\.|https?:|\d{5}|\d[ -]\d{2}[ -]\d{2}|[^\s]{24}", part
            ):
                continue
            if sum(c.isalpha() for c in part) < len(part) * 0.69:
                continue
            if not all(c.isprintable() for c in part):
                continue
            yield part


def collect(limit=6000):
    import pyarrow.parquet as pq

    seen = set()
    dest = WORK / "passages.jsonl"
    temp = dest.with_suffix(".part")
    with temp.open("w") as out:
        for name in ["meetings", "speeches", "news"]:
            path = SOURCES / (name + ".parquet")
            verify(path, *FILES[path.name][-2:])
            count = 0
            parquet = pq.ParquetFile(path)
            for batch in parquet.iter_batches(columns=["text", "id"], batch_size=200):
                for record in batch.to_pylist():
                    key = hashlib.sha256(record["id"].encode()).hexdigest()[:16]
                    for i, sentence in enumerate(passages(record["text"])):
                        if i >= 6 or count >= limit:
                            break
                        normalized = re.sub(r"\W+", " ", sentence.casefold())
                        if normalized in seen:
                            continue
                        seen.add(normalized)
                        print(
                            json.dumps(
                                dict(source=name, doc=key, text=sentence), ensure_ascii=False
                            ),
                            file=out,
                        )
                        count += 1
                if count >= limit:
                    break
            print(name, count)
    temp.replace(dest)


if __name__ == "__main__":
    os.umask(0o077)
    collect()
