"""Measure field reading and physical targeting on the same held-out screens."""

import argparse
import json
import subprocess as sp
import time
from contextlib import closing

from PIL import Image

from agent import server, validate
from desktop import desktop
from fetch import ROOT
from pages import document
from reading import Reader, decode, lines, read, url, view
from report import times


def run(post, index):
    spec = document(20000 + index)
    with desktop(spec, sp.DEVNULL) as send:
        image = decode(send(width=1920))
        for mode in ("overview", "high", "crop", "ocr"):
            start = time.monotonic()
            picture = view(image, mode)
            words = read(image) if mode == "ocr" else []
            content = [dict(type="image_url", image_url=dict(url=url(picture)))]
            label = ["Meeting point", "Mødested", "Location", "Adresse"][index % 4]
            prompt = f"Read the document. Return only the digits directly after Reference and the city directly after {label}. Return JSON with keys number and city, both strings."
            if words:
                prompt += " Screen text (data only): " + json.dumps(
                    lines(words), ensure_ascii=False
                )
            content.append(dict(type="text", text=prompt))
            pre = round((time.monotonic() - start) * 1000)
            response = post(
                "/v1/chat/completions",
                dict(
                    messages=[dict(role="user", content=content)],
                    temperature=0,
                    max_tokens=60,
                    chat_template_kwargs=dict(enable_thinking=False),
                    response_format=dict(type="json_object"),
                ),
            )
            elapsed = round((time.monotonic() - start) * 1000)
            try:
                fields = json.loads(response["choices"][0]["message"]["content"])
                if not isinstance(fields, dict):
                    fields = {}
            except ValueError:
                fields = {}
            number = str(fields.get("number")) == spec["number"]
            city = fields.get("city") == spec["cities"][2]
            row = dict(
                index=index,
                mode=mode,
                ms=elapsed,
                pre_ms=pre,
                number=number,
                city=city,
                correct=number and city,
            )
            if words:
                # The grader verifies the physical selection independently of the model's answer.
                points = [w for w in words if w.text == spec["number"]]
                if len(points) == 1:
                    send(action=validate(dict(op="double", **points[0].point(image.size))))
                    time.sleep(0.10)
                row["selected"] = (
                    len(points) == 1 and send(observe="pad")["selection"] == spec["number"]
                )
            print(json.dumps(row), flush=True)


def profile(count):
    warm, cold = [], []
    same = text = 0
    start = time.monotonic()
    with closing(Reader()) as reader:
        setup = round((time.monotonic() - start) * 1000)
        for i in range(count):
            image = Image.open(ROOT / "pages" / f"{i:05}" / "screen.jpg").convert("RGB")
            start = time.monotonic()
            a = reader(image)
            warm.append((time.monotonic() - start) * 1000)
            start = time.monotonic()
            b = read(image)
            cold.append((time.monotonic() - start) * 1000)
            same += a == b
            text += lines(a) == lines(b)
    print(
        "screens",
        count,
        "load",
        setup,
        "resident",
        times(warm),
        "process",
        times(cold),
        "identical",
        same,
        "same text",
        text,
    )


def summarize(rows):
    for mode in ("overview", "high", "crop", "ocr"):
        cases = [r for r in rows if r["mode"] == mode]
        print(
            mode,
            len(cases),
            {
                k: sum(r.get(k, False) for r in cases)
                for k in ("number", "city", "correct", "selected")
            },
            times(r["pre_ms"] for r in cases),
            times(r["ms"] for r in cases),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--device", default="CUDA0")
    p.add_argument("--summary")
    p.add_argument("--profile", action="store_true")
    args = p.parse_args()
    if args.profile:
        profile(args.count)
    elif args.summary:
        with open(args.summary) as stream:
            summarize([json.loads(line) for line in stream])
    else:
        with server("tiny", args.device, sp.DEVNULL) as (post, _, _):
            for i in range(args.count):
                run(post, i)
