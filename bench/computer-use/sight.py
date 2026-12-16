"""Measure whether a controller responds to actual screen state, without sending input."""

import argparse
import base64
import io
import json
import random
import subprocess
from collections import Counter

from PIL import Image, ImageChops

from agent import plan, server
from intentions import TOTAL, TRAIN, records


def variations(clean, other, seed):
    image = Image.open(io.BytesIO(clean)).convert("RGB")
    noise = Image.frombytes(
        "L", image.size, random.Random(seed).randbytes(image.width * image.height)
    )
    damaged = ImageChops.blend(image, noise.convert("RGB"), 0.6)
    for name, value in (
        ("visible", clean),
        ("swapped", other),
        ("hidden", Image.new("RGB", image.size, "gray")),
        ("noisy", damaged),
    ):
        if isinstance(value, Image.Image):
            buf = io.BytesIO()
            value.save(buf, "PNG")
            value = buf.getvalue()
        yield name, dict(image=base64.b64encode(value).decode())


def audit(post, count):
    summary = Counter()
    for i in range(TRAIN, TRAIN + count):
        demos = {item["kind"]: (folder, item) for folder, item in records(i, i + 1)}
        for family in [
            ("period", "selection", "covered"),
            ("trim", "selected-trim", "covered-trim"),
            ("select", "already", "dialog"),
        ]:
            for n, kind in enumerate(family):
                folder, item = demos[kind]
                other = demos[family[(n + 1) % 3]][0]
                state = dict(
                    instruction=item["instruction"], last_dictation=item["recent"], actions=[]
                )
                target = (item["actions"] or [dict(op="done")])[0]
                for mode, frame in variations(
                    (folder / "0.jpg").read_bytes(), (other / "0.jpg").read_bytes(), i
                ):
                    try:
                        actual = plan(post, state, [frame], "solo")[0]
                    except (ValueError, TypeError, KeyError, IndexError):
                        actual = None
                    summary[mode] += int(actual == target)
                    print(
                        json.dumps(
                            dict(group=i, kind=kind, mode=mode, target=target, action=actual)
                        ),
                        flush=True,
                    )
    print(json.dumps(dict(matches=summary, trials=count * 9)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", choices=["policy-mixed-1", "policy-intent-1"], default="policy-intent-1"
    )
    parser.add_argument("--groups", type=int, choices=range(1, TOTAL - TRAIN + 1), default=8)
    parser.add_argument("--device", default="CUDA0")
    args = parser.parse_args()
    with server(args.model, args.device, subprocess.DEVNULL) as (post, _, _):
        audit(post, args.groups)
