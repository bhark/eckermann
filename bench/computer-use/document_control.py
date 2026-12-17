"""Plan word-level edits on screenshots, rechecking each input against the live display."""

import re
import time

from PIL import ImageChops

from agent import validate
from page_policy import propose
from reading import decode, read, resolve, view


def validate_steps(plan, instruction, words, size):
    if not isinstance(plan, dict) or set(plan) != {"steps"}:
        raise ValueError("invalid plan")
    steps = plan["steps"]
    if (
        not isinstance(steps, list)
        or not 1 <= len(steps) <= 8
        or not all(isinstance(s, dict) for s in steps)
    ):
        raise ValueError("invalid steps")
    if len(steps) == 1 and steps[0].get("op") == "ask":
        validate(steps[0])
        return steps
    permitted = set(re.findall(r"\w+", instruction))
    # Later references must survive earlier replacements without changing ordinal.
    touched = set()
    inserted_words = set()
    for i, step in enumerate(steps):
        if i % 2 == 0:
            resolve(words, step, size)
            token = step["word"].casefold()
            if token in touched or token in inserted_words:
                raise ValueError("edits need independent targets")
            touched.add(token)
        else:
            validate(step)
            if step["op"] != "type" or not step["text"].isalnum() or step["text"] not in permitted:
                raise ValueError("inserted text must be a word in the request")
            inserted_words.add(step["text"].casefold())
    return steps


def changed(before, after):
    if before.size != after.size:
        return True
    mask = ImageChops.difference(before, after).convert("L")
    return sum(mask.histogram()[42:]) > 60


def selected(before, after, box):
    """Check that the word's background changed across most of its width."""
    if before.size != after.size:
        return False
    left, top, right, bottom = box
    # Reject full-window changes and selection spill into adjacent words.
    margin = max(6, (bottom - top) // 2)
    for x1, x2 in ((left - margin * 3, left - margin), (right + margin, right + margin * 3)):
        side = (x1, top, x2, bottom)
        if changed(before.crop(side), after.crop(side)):
            return False
    delta = ImageChops.difference(before.crop(box), after.crop(box)).convert("L")
    mask = delta.point(lambda x: 255 if x > 45 else 0)
    fraction = sum(mask.getprojection()[0]) / max(1, right - left)
    return fraction > 0.75 and mask.histogram()[255] > 0.35 * max(
        1, (right - left) * (bottom - top)
    )


def inserted(words, box, text):
    left, top, _, bottom = box
    return any(
        abs(w.box[0] - left) < 10
        and abs(w.box[1] - top) < max(6, bottom - top)
        and w.text.strip(".,?!:;()[]|") == text
        and w.confidence >= 55
        for w in words
    )


def inspect_line(image, box, reader):
    """Keep the text cursor out of the retry crop when it stands above the glyphs."""
    left, top, right, bottom = box
    height = bottom - top
    gap = max(6, height // 3)
    y1, y2 = max(0, top - gap), min(image.height, bottom + gap)
    end = min(image.width, right + 310)
    strip = image.crop((left, y1, end, y2)).convert("L")
    pixels = strip.load()
    # A narrow dark vertical stroke can cause OCR to merge the next word.
    # Limit the reading region without editing pixels or dispatching a key.
    for x in range(4, strip.width - 2):
        if all(
            pixels[x, y] < 150
            for y in range(max(0, top - y1 - 2), min(strip.height, bottom - y1 + 2))
        ):
            if top > y1 and all(pixels[x + offset, top - y1 - 1] > 175 for offset in (-2, 2)):
                end = left + x
                break
    return reader(image, (max(0, left - 4), y1, end, y2), single_line=True)


def execute(
    send,
    post,
    instruction,
    row,
    *,
    mode="overview",
    memory=None,
    cancelled=None,
    video=None,
    prepared=None,
    reader=read,
    inspect=False,
    check_parts=False,
):
    start = time.monotonic()

    def elapsed():
        return round((time.monotonic() - start) * 1000)

    def grab():
        frame = video.grab()[0] if video else send(width=1920)
        return frame, decode(frame)

    def stopped():
        return cancelled is not None and cancelled.is_set()

    def pause(reason):
        row["reason"] = reason
        return "paused"

    def dispatch(action, expected, image):
        if stopped() or elapsed() > 30000:
            return False
        frame, new = grab()
        if frame.get("cursor") != expected.get("cursor") or changed(image, new) or stopped():
            return False
        row["events"].append(dict(action=action, dispatch=elapsed()))
        send(action=action)
        return True

    frame, image = grab()
    if prepared and prepared[0] == frame["image"]:
        words = prepared[1]
        row["prefetched"] = True
    else:
        words = reader(image)
    row["read_ms"] = elapsed()
    if stopped():
        return "interrupted"
    plan = propose(post, instruction, view(image, mode), words, memory, inspect=inspect)
    if (
        inspect
        and isinstance(plan, dict)
        and set(plan) == {"steps"}
        and isinstance(plan["steps"], list)
        and len(plan["steps"]) == 1
    ):
        step = plan["steps"][0]
        if isinstance(step, dict) and step.get("op") == "inspect":
            if set(step) != {"op", "x", "y"} or any(
                type(step[k]) is not int or not 0 <= step[k] <= 1000 for k in ("x", "y")
            ):
                return pause("invalid inspection point")
            if stopped():
                return "interrupted"
            row["focus"] = (step["x"], step["y"])
            plan = propose(post, instruction, view(image, "crop", row["focus"]), words, memory)
    row["plan_ms"] = elapsed() - row["read_ms"]
    if stopped():
        return "interrupted"
    try:
        # Validate even the last step before sending the first click.
        steps = validate_steps(plan, instruction, words, image.size)
    except ValueError as exc:
        return pause(str(exc))
    row["plan"] = steps
    if steps[0]["op"] == "ask":
        row["events"].append(dict(action=steps[0], dispatch=elapsed()))
        return "ask"
    if check_parts:
        # A valid edit may still omit part of a request. Require agreement with
        # independent readings of complete sentences before changing the screen.
        parts = re.split(r"(?<=[.!?])\s+", instruction.strip())
        if len(parts) > 4:
            return pause("too many sentences to verify")
        if len(parts) > 1:
            individual = []
            picture = view(image, mode)
            for part in parts:
                if stopped():
                    return "interrupted"
                proposed = propose(post, part, picture, words, memory)
                try:
                    individual.extend(validate_steps(proposed, part, words, image.size))
                except ValueError:
                    return pause("could not verify each sentence")
            row["check_ms"] = elapsed() - row["read_ms"] - row["plan_ms"]
            if individual != steps:
                return pause("the plan disagrees with the individual sentences")
    for i in range(0, len(steps), 2):
        if stopped():
            return "interrupted"
        try:
            click, word = resolve(words, steps[i], image.size)
        except ValueError as exc:
            return pause(str(exc))
        if not dispatch(click, frame, image):
            return pause("screen changed before selection")
        for _ in range(4):
            time.sleep(0.05)
            marked, highlight = grab()
            if selected(image, highlight, word.box):
                break
        else:
            return pause("selection not confirmed")
        if i + 1 == len(steps):
            return "done"
        write = steps[i + 1]
        if not dispatch(write, marked, highlight):
            return pause("selection changed before insertion")
        time.sleep(0.06)
        frame, image = grab()
        if stopped():
            return "interrupted"
        # A visual retry never repeats a potentially destructive input.
        words = reader(image)
        if not inserted(words, word.box, write["text"]):
            row["inspections"] = row.get("inspections", 0) + 1
            if not inserted(inspect_line(image, word.box, reader), word.box, write["text"]):
                return pause("insertion not confirmed")
        row["completed"] = i // 2 + 1
    return "done"
