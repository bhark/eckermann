"""Turn human actions and pre-action video frames into offline supervision."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess as sp
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from zipfile import ZipFile

from PIL import Image

from agent import validate
from workflow_sources import FILES, SOURCES, WORK, verify

MEDIA = WORK / "human"
APPS = ("writer", "gedit", "onlyoffice")


def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def partition(instruction):
    """Keep exact repetitions and variants that differ only by digits together."""
    key = re.sub(r"\d+", "#", normalize(instruction))
    return (
        "validation" if int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 5 == 0 else "train"
    )


def point(par, w, h):
    return dict(x=round(par["x"] * 1000 / w), y=round(par["y"] * 1000 / h))


def action(events, i, w, h):
    event = events[i]
    p = event["action_params"]
    op = event["action_type"]
    if op == "CLICK":
        button = p.get("text", "left").lower()
        count = int(p.get("numClicks", 1))
        if (button, count) not in (("left", 1), ("left", 2), ("right", 1)):
            return
        return dict(
            op="right" if button == "right" else "double" if count == 2 else "click",
            **point(p, w, h),
        )
    if (
        op == "MOUSE_DOWN"
        and i
        and i + 2 < len(events)
        and events[i + 1]["action_type"] == "DRAG_TO"
    ):
        start = events[i - 1]["action_params"]
        if "x" in start and "y" in start:
            end = point(events[i + 1]["action_params"], w, h)
            return dict(op="drag", **point(start, w, h), x2=end["x"], y2=end["y"])
    if op in ("PRESS", "HOTKEY"):
        key = p.get("key") or p.get("text", "")
        key = re.sub(r"\s+", "", key).lower().replace("control", "ctrl")
        return validate(dict(op="key", key=key))
    if op == "TYPING":
        text = p.get("text", "")
        if safe_literal(text):
            return dict(op="type", text=text)


def safe_literal(text):
    return (
        isinstance(text, str) and 0 < len(text) <= 64 and bool(re.fullmatch(r"[\w ,.'?!-]+", text))
    )


def eligible(a):
    if a is None:
        return False
    validate(a)
    if a["op"] != "key":
        return True
    # Train ordinary document interactions only. Never replay imported commands.
    return bool(
        re.fullmatch(
            r"(?:ctrl\+)?(?:shift\+)?(?:[abcefhiklruvyz]|Home|End|Left|Right|Up|Down|Tab|Escape|Return|BackSpace|Delete|space|[0-9])",
            a["key"],
        )
    )


def clean(task):
    return 3 <= len(task) <= 360 and not re.search(
        r"@|https?:|www\.|\d{7}|password|credential|terminal|shell|log in|sign.in|mailto:|upload|download|e-?mail|browser|script|execute|macro|passcode|secret|account|private|payment|credit card|[\\/]",
        task,
        re.I,
    )


def save_image(folder, pos, raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width > 6000 or im.height > 4200 or im.width < 400:
            raise ValueError("unexpected frame size")
        im = im.convert("RGB")
        im.thumbnail((1280, 900), Image.Resampling.LANCZOS)
        im.save(folder / f"{pos}.jpg", quality=92)


def finish(folder, record):
    tmp = folder / "record.tmp"
    tmp.write_text(json.dumps(record, ensure_ascii=False))
    tmp.replace(folder / "record.json")


def extract(item):
    app, key = item
    folder = MEDIA / app / key
    if (folder / "record.json").exists():
        return len(json.loads((folder / "record.json").read_text())["steps"])
    with ZipFile(SOURCES / f"{app}.zip") as z:
        task = json.loads(z.read(f"{key}/action_log.json"))
        meta = json.loads(z.read(f"{key}/video/video_metadata.json"))
        instruction = task["task_instruction"].strip()
        if not clean(instruction) or not meta.get("can_be_loaded"):
            return 0
        w, h = meta["width"], meta["height"]
        events = task["action_log"]
        pairs = []
        held = False
        for i, event in enumerate(events):
            if event["action_type"] in ("KEY_DOWN", "KEY_UP"):
                held = event["action_type"] == "KEY_DOWN"
            if held:
                continue
            try:
                a = action(events, i, w, h)
                if not eligible(a):
                    continue
            except (TypeError, KeyError, ValueError):
                continue
            ts = float(event["timestamp"])
            # Sample before dispatch to avoid training on the outcome.
            frame = max(0, int((ts - 0.15) * meta["fps"]))
            if frame >= meta["total_frames"] or (pairs and frame <= pairs[-1][0]):
                continue
            pairs.append((frame, ts, a))
        if not pairs:
            return 0
        path = next(
            p
            for p in z.namelist()
            if p.startswith(key + "/video/") and p.endswith((".mp4", ".webm"))
        )
        if z.getinfo(path).file_size > 128_000_000:
            raise ValueError("unexpected video size")
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            from pathlib import Path

            src = Path(temp) / Path(path).name
            src.write_bytes(z.read(path))
            expr = "+".join(f"eq(n\\,{n})" for n, _, _ in pairs)
            sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-nostdin",
                    "-protocol_whitelist",
                    "file",
                    "-threads",
                    "1",
                    "-i",
                    src,
                    "-vf",
                    "select=" + expr + ",scale=1280:-2",
                    "-fps_mode",
                    "vfr",
                    "-threads",
                    "1",
                    "-q:v",
                    "2",
                    "-start_number",
                    "0",
                    str(Path(temp) / "%d.jpg"),
                ],
                timeout=120,
                check=True,
            )
            steps = []
            for pos, (n, ts, a) in enumerate(pairs):
                frame = Path(temp) / f"{pos}.jpg"
                if not frame.is_file():
                    break
                save_image(folder, pos, frame.read_bytes())
                steps.append(dict(index=pos, source_frame=n, at=ts, action=a))
    if steps:
        finish(
            folder,
            dict(
                source="VideoCUA",
                app=app,
                id=key,
                instruction=instruction,
                partition=partition(instruction),
                steps=steps,
            ),
        )
    return len(steps)


def videos():
    for app in APPS:
        path = SOURCES / (app + ".zip")
        verify(path, *FILES[path.name][-2:])
        with ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if re.fullmatch(r"\d+/action_log.json", name):
                    yield app, name.split("/")[0]


def records():
    for path in sorted(MEDIA.glob("*/*/record.json")):
        yield path.parent, json.loads(path.read_text())


def summary():
    totals = Counter()
    for folder, item in records():
        idx = item["app"], item["partition"]
        totals[idx, "tasks"] += 1
        for step in item["steps"]:
            totals[idx, "actions"] += 1
            totals[idx, step["action"]["op"]] += 1
    for app, part in sorted({k for k, _ in totals}):
        print(app, part, {k: n for (key, k), n in totals.items() if key == (app, part)})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--summary", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    if not args.summary:
        with ProcessPoolExecutor(args.workers) as pool:
            result = list(pool.map(extract, videos()))
        print("trajectories", len(result), "steps", sum(result))
    summary()
