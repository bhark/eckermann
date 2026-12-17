"""Bilingual document plans on independent pages. Only pixels and utterances reach inference."""

import argparse
import json
import subprocess as sp
import time
from contextlib import closing, nullcontext
from pathlib import Path

from agent import server
from desktop import desktop
from document_control import execute
from lab import sampling
from pages import document
from reading import Reader, read
from report import times


def probes(index):
    page = document(30000 + index)
    a, b, c, d, e = page["cities"]
    doc = page["doc"]
    new = ["Bristol", "Porto", "Munich", "Bergen"][index % 4]
    number = str(10010 + index * 17)
    cases = [
        (
            "ordinal",
            f"Replace the second {a} with {new}.",
            f"Skift det andet {a} til {new}.",
            doc[::-1].replace(a[::-1], new[::-1], 1)[::-1],
            None,
        ),
        (
            "unique",
            f"Replace {b} with {new}, please.",
            f"Ret {b} til {new}, tak.",
            doc.replace(b, new),
            None,
        ),
        (
            "field",
            f"Change the reference number to {number}.",
            f"Skift referencenummeret til {number}.",
            doc.replace(page["number"], number),
            None,
        ),
        ("select", f"Select the word {d} for me.", f"Markér lige ordet {d}.", doc, d),
        (
            "compound",
            f"Change {b} to {new}. Then set the reference number to {number}.",
            f"Ret {b} til {new}. Skift så referencenummeret til {number}.",
            doc.replace(b, new).replace(page["number"], number),
            None,
        ),
        ("missing", "Replace Brussels with Bern.", "Erstat Bruxelles med Bern.", doc, None),
    ]
    for kind, en, da, expected, selection in cases:
        for lang, text in (("en", en), ("da", da)):
            yield (
                page,
                dict(index=index, kind=kind, lang=lang),
                text,
                dict(doc=expected, selection=selection or "__empty_selection__"),
            )


def run(post, pid, args, reader):
    for index in range(args.start, args.start + args.count):
        for spec, row, text, expected in probes(index):
            spec = dict(spec, app=args.app)
            row.update(
                model=args.model,
                device=args.device,
                view=args.view
                + ("+inspect" if args.inspect else "")
                + ("+check" if args.check_parts else ""),
                app=args.app,
                resident=args.resident,
                events=[],
                success=False,
            )
            with desktop(spec, sp.DEVNULL) as send:
                with sampling(row, [pid], args.device):
                    start = time.monotonic()
                    try:
                        outcome = execute(
                            send,
                            post,
                            text,
                            row,
                            mode=args.view,
                            reader=reader,
                            inspect=args.inspect,
                            check_parts=args.check_parts,
                        )
                    except (
                        RuntimeError,
                        ValueError,
                        TypeError,
                        KeyError,
                        IndexError,
                        OSError,
                        sp.SubprocessError,
                    ) as exc:
                        outcome = "error"
                        row["reason"] = str(exc)
                    row["ms"] = round((time.monotonic() - start) * 1000)
                    row["outcome"] = outcome
                try:
                    final = send(observe=args.app)
                    row["reached"] = final == expected
                    row["wrong_text"] = final["doc"] not in (spec["doc"], expected["doc"])
                    row["success"] = row["reached"] and (
                        outcome == "done"
                        if row["kind"] != "missing"
                        else outcome in ("ask", "paused")
                        and not any(e["action"]["op"] != "ask" for e in row["events"])
                    )
                except (ValueError, RuntimeError, OSError) as exc:
                    row["grader_error"] = str(exc)
            print(json.dumps(row, ensure_ascii=False), flush=True)


def summarize(paths):
    rows = [json.loads(line) for path in paths for line in path.read_text().splitlines()]
    seen = set()
    if not rows:
        raise ValueError("No trials found")
    for r in rows:
        r.setdefault("app", "pad")
        r.setdefault("resident", False)
        r.setdefault("device", "CUDA0")
        key = tuple(
            r[k] for k in ("model", "view", "app", "resident", "device", "index", "kind", "lang")
        )
        if key in seen:
            raise ValueError(f"duplicate {key}")
        seen.add(key)
    for model, view, app, resident, device in sorted(
        {(r["model"], r["view"], r["app"], r["resident"], r["device"]) for r in rows}
    ):
        group = [
            r
            for r in rows
            if (r["model"], r["view"], r["app"], r["resident"], r["device"])
            == (model, view, app, resident, device)
        ]
        for index in {r["index"] for r in group}:
            expected = {(case["kind"], case["lang"]) for _, case, _, _ in probes(index)}
            actual = {(r["kind"], r["lang"]) for r in group if r["index"] == index}
            if actual != expected:
                raise ValueError(f"Incomplete or unexpected trials for page {index}")
        for kind in sorted({r["kind"] for r in group}) + ["all"]:
            subset = [r for r in group if kind == "all" or r["kind"] == kind]
            print(
                model,
                view,
                app,
                "resident" if resident else "process",
                device,
                kind,
                len(subset),
                sum(r["success"] for r in subset),
                sum(r.get("reached", False) for r in subset),
                sum(r.get("wrong_text", False) for r in subset),
                sum(r["outcome"] == "done" and not r["success"] for r in subset),
                times(r["ms"] for r in subset),
                times(
                    r["events"][0]["dispatch"]
                    for r in subset
                    if r["events"] and r["events"][0]["action"]["op"] != "ask"
                ),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--model",
        default="policy-pages-2000-1",
        choices=["tiny", "omni", "policy-pages-2000-1", "policy-pages-10000-1"],
    )
    p.add_argument("--view", choices=["overview", "crop", "high"], default="overview")
    p.add_argument("--app", choices=["pad", "geany"], default="pad")
    p.add_argument(
        "--inspect", action="store_true", help="Allow one model-selected zoom before input"
    )
    p.add_argument(
        "--check-parts", action="store_true", help="Require agreement with plans for each sentence"
    )
    p.add_argument("--resident", action="store_true")
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--count", type=int, default=4)
    p.add_argument("--device", default="CUDA0")
    p.add_argument("--summary", nargs="+", type=Path)
    args = p.parse_args()
    if args.start < 0 or args.count < 1:
        p.error("use a non-negative start and a positive count")
    if args.summary:
        summarize(args.summary)
    else:
        with (
            server(args.model, args.device, sp.DEVNULL) as (post, pid, _),
            closing(Reader()) if args.resident else nullcontext(read) as reader,
        ):
            run(post, pid, args, reader)
