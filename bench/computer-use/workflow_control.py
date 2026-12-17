"""Check and execute a learned sequence on the disposable display, using pixels only."""

import re
import time
from dataclasses import replace

import numpy as np
from PIL import ImageChops

from document_control import changed, inspect_line, selected
from reading import decode, lines
from workflow_dialogue import GRID, TURN
from workflow_policy import LIMIT, basic, clean_word, locate, propose, target
from workflow_read import box_for, reread, secondary, spans, surface, variants


def literal(text, source, flags=0):
    return bool(re.search(r"(?<!\w)" + re.escape(text) + r"(?!\w)", source, flags))


class Insertion:
    """Keep one short-lived screen reference for the last live paste."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.last = None

    def remember(self, before, after):
        self.clear()
        if before["cursor"] == after["cursor"] and changed(decode(before), decode(after)):
            self.last = time.monotonic(), after

    def matches(self, frame, image):
        if self.last is None:
            return False
        when, pasted = self.last
        if time.monotonic() - when > 60 or pasted["cursor"] != frame["cursor"]:
            return False
        if frame["image"] == pasted["image"]:
            return True
        old = decode(pasted)
        if old.size != image.size:
            return False
        # A blinking caret in the guest is a single narrow vertical stroke.
        delta = ImageChops.difference(old, image).convert("L").point(lambda x: 255 if x > 42 else 0)
        box = delta.getbbox()
        if not box:
            return False
        x, y, right, bottom = box
        return right - x <= 2 and 10 <= bottom - y <= 44 and delta.histogram()[255] >= bottom - y


def validate_dialog(steps, instruction):
    """Only permit two bounded numeric fields in a complete modal interaction."""
    if (
        len(steps) != 8
        or steps[1:3] != ["Tab", "ctrl+a"]
        or steps[4:6] != ["Tab", "ctrl+a"]
        or steps[-1] != "Return"
    ):
        raise ValueError("incomplete dialog input")
    fields = [steps[3], steps[6]]
    if any(v not in list("23456789") for v in fields):
        raise ValueError("unsupported grid dimensions")
    # Verify both proposed numeric fields against their units. Cell count
    # alone cannot establish the height of a grid.
    tokens = re.findall(r"\w+", instruction.casefold())
    if any(t in {"cells", "cell", "celler", "celle"} for t in tokens):
        raise ValueError("ambiguous cell count")
    units = (
        {"column", "columns", "cols", "kolonne", "kolonner", "spalter"},
        {"row", "rows", "række", "rækker"},
    )
    for field, field_units in zip(fields, units):
        names = {
            field,
            "zero one two three four five six seven eight nine".split()[int(field)],
            "nul en to tre fire fem seks syv otte ni".split()[int(field)],
        }
        mentioned = [a for a, b in zip(tokens, tokens[1:]) if b in field_units]
        if len(mentioned) != 1 or mentioned[0] not in names:
            raise ValueError("specify both rows and columns")


def split_boundary(step, words, size):
    """Only allow an implicit split at a single sentence boundary on the final line."""
    _, span = locate(step, words, size)
    if len(span) != 1 or not step.startswith("@0 "):
        raise ValueError("ambiguous split point")
    row = [w for w in words if w.line == words[-1].line]
    stops = [w for w in row[:-1] if w.text.endswith((".", "!", "?"))]
    if (
        len(lines(words)) < 3
        or stops != span
        or not row[-1].text.rstrip("|").endswith((".", "!", "?"))
        or not re.fullmatch(r"[^\W_]+[.!?]", span[0].text)
    ):
        raise ValueError("no unique sentence boundary")
    index = row.index(span[0])
    following = row[index + 1]
    gap = following.box[0] - span[0].box[2]
    if index < 1 or not 1 <= gap <= 15 or following.confidence < 55:
        raise ValueError("uncertain separator")
    return index + 1


def split_confirmed(words, after, offset, before_image, after_image, reader):
    """Require the words on either side of the break to survive on separate lines."""
    source = [w for w in words if w.line == words[-1].line]
    order = list(dict.fromkeys(w.line for w in after))
    if len(order) != len(lines(words)) + 1:
        return False

    def normalized(row):
        return [w.text.strip("|[]").casefold() for w in row if w.text.strip("|[]")]

    for part, line in zip((source[:offset], source[offset:]), order[-2:]):
        moved = [w for w in after if w.line == line]
        if normalized(part) == normalized(moved):
            continue
        # A caret or a diacritic can change the whole-page transcription.
        # Compare the same words independently at their old and new locations.
        a = reader(before_image, box_for(part, before_image, 3), single_line=True)
        b = reader(after_image, box_for(moved, after_image, 3), single_line=True)
        if not normalized(a) or len(normalized(a)) != len(part) or normalized(a) != normalized(b):
            return False
    return True


def check(steps, instruction, recent, words, size):
    if (
        not isinstance(steps, list)
        or not 1 <= len(steps) <= LIMIT
        or not all(isinstance(s, str) and 0 < len(s) <= 120 for s in steps)
    ):
        raise ValueError("invalid input plan")
    if steps in (["?"], [GRID], ["."]):
        return
    if not instruction.strip() or len(instruction) > 1200:
        raise ValueError("invalid instruction length")
    if "ctrl+z" in steps and (not recent.strip() or steps != ["ctrl+z"]):
        raise ValueError("no isolated recent insertion to undo")
    if any(s.startswith("=") for s in steps):
        # A misheard fragment consisting entirely of copied text provides
        # no independent indication that a replacement was requested.
        copied = {
            part.casefold()
            for step in steps
            if step.startswith(("@", "="))
            for part in (step[3:] if step.startswith("@") else step[1:]).split()
        }
        if not set(re.findall(r"[^\W_]+", instruction.casefold())) - copied:
            raise ValueError("no instruction beyond the copied words")
    section = "ctrl+F12" in steps and steps[0].startswith("@")
    if section:
        if steps[1:10] != [
            "Right",
            "Delete",
            "Return",
            "Up",
            "Up",
            "Home",
            "ctrl+1",
            "Down",
            "Home",
        ] or steps[10:11] != ["ctrl+F12"]:
            raise ValueError("unscoped structure change")
        split_boundary(steps[0], words, size)
        validate_dialog(steps[10:], instruction)
        return
    referenced = set()
    for i, step in enumerate(steps):
        if step.startswith("@"):
            n, text = target(step)
            token = text.casefold()
            # A very short transcript may have lost a letter that changes the
            # entire instruction. Ask for enough context to identify the word.
            if text.isalpha() and len(text) <= 2 and len(re.findall(r"\w+", instruction)) <= 2:
                raise ValueError("give more context for this short target")
            if referenced.intersection(token.split()):
                raise ValueError("dependent targets")
            if not literal(text, instruction, re.I):
                # References to prior speech without a spoken name are restricted
                # to the whole last insertion or its final word. The only other
                # implicit target is a unique visible number.
                tokens = re.findall(r"[^\W_]+", recent.casefold())
                if literal(text, recent, re.I):
                    allowed = (
                        tokens[-1:]
                        if steps[i + 1 : i + 2] and steps[i + 1].startswith("=")
                        else tokens
                    )
                    if token.split() != allowed:
                        raise ValueError("uncertain reference to recent speech")
                elif not text.isdecimal():
                    raise ValueError("target not grounded in speech")
            if n > 2:
                raise ValueError("unsupported ordinal")
            _, span = locate(step, words, size)
            if len(steps) == 1 and len(span) == 1:
                # If an adjacent word in the request also appears beside the
                # selection on screen, a one-word prediction can be incomplete.
                idx = words.index(span[0])
                parts = re.findall(r"[^\W_]+", instruction.casefold())
                for j, part in enumerate(parts):
                    if part != token:
                        continue
                    for direction in (-1, 1):
                        k, p = idx + direction, j + direction
                        if (
                            0 <= k < len(words)
                            and 0 <= p < len(parts)
                            and words[k].line == span[0].line
                        ):
                            if clean_word(words[k].text) in variants(parts[p]) | {parts[p]}:
                                raise ValueError("possible incomplete phrase")
            referenced.update(token.split())
        else:
            basic(step)
        if step.startswith("="):
            if i == 0 or not steps[i - 1].startswith("@"):
                raise ValueError("a replacement requires a selection")
            if not literal(step[1:], instruction):
                raise ValueError("replacement absent from request")
            referenced.update(step[1:].casefold().split())
    modal = "ctrl+F12" in steps
    if modal:
        pos = steps.index("ctrl+F12")
        validate_dialog(steps[pos:], instruction)
        steps = steps[:pos]
        if not steps:
            return
        if steps[0] != "ctrl+Home":
            raise ValueError("unscoped dialog")
    if any(s.isdecimal() or s == "Tab" for s in steps):
        raise ValueError("unscoped dialog input")
    if steps in (["ctrl+a"], ["ctrl+z"], ["ctrl+End", "period"]):
        return
    if steps[0].startswith("@"):
        # A destructive key may only operate on a newly verified selection or
        # on the following separator during a split. No free cursor movement.
        if steps[1:] in (
            ["Home", "shift+Down", "BackSpace"],
            ["Home", "shift+End"],
            ["Right", "Delete", "Return"],
        ):
            _, span = locate(steps[0], words, size)
            if "Delete" in steps:
                end = words.index(span[-1]) + 1
                if (
                    end >= len(words)
                    or words[end].line != span[-1].line
                    or not span[-1].text.isalnum()
                ):
                    raise ValueError("no visible word after split")
            if "BackSpace" in steps and span[-1].line == words[-1].line:
                raise ValueError("line break below target not visible")
            return
        if any(not s.startswith("=" if i % 2 else "@") for i, s in enumerate(steps)):
            raise ValueError("unverified selection sequence")
        return
    if steps[0] != "ctrl+Home" or not words:
        raise ValueError("unsupported operation")
    if not any(s in ("ctrl+1", "ctrl+2") for s in steps):
        raise ValueError("no supported style")
    if steps.count("Down") > 2 or steps.count("ctrl+Home") > 2 or steps.count("BackSpace") > 1:
        raise ValueError("repeated movement or deletion")
    if not modal and any(s not in ("ctrl+Home", "ctrl+1", "ctrl+2", "Down") for s in steps):
        raise ValueError("unscoped structure change")
    if not modal and steps[-1] not in ("ctrl+1", "ctrl+2"):
        raise ValueError("incomplete style change")
    if modal:
        # Splitting at a word boundary is only established on a two-word line
        # immediately below a title. Do not extrapolate to longer paragraphs.
        rows = lines(words)
        if len(rows) != 2 or len(rows[1].split()) != 2 or len(steps) != 10:
            raise ValueError("unverified document structure")
        if (
            steps[1] not in ("ctrl+1", "ctrl+2")
            or steps[2:5] != ["Down", "Home", "ctrl+Right"]
            or steps[5:7] != ["BackSpace", "Return"]
            or steps[7:] != ["ctrl+Home", "Down", "Home"]
        ):
            raise ValueError("incomplete structural change")


def confirmed(words, box, text):
    left, top, _, bottom = box
    parts = text.split()
    for i, w in enumerate(words):
        if abs(w.box[0] - left) >= 10 or abs(w.box[1] - top) >= max(6, bottom - top):
            continue
        span = words[i : i + len(parts)]
        if (
            len(span) == len(parts)
            and len({s.line for s in span}) == 1
            and all(
                s.confidence >= 55 and s.text.strip(".,?!:;()[]|«»“”\"'") == part
                for s, part in zip(span, parts)
            )
        ):
            return True
    return False


def highlight(before, after, span):
    left = min(w.box[0] for w in span)
    right = max(w.box[2] for w in span)
    top = min(w.box[1] for w in span)
    bottom = max(w.box[3] for w in span)
    return selected(before, after, (left, top, right, bottom))


def inset(image, word, leading):
    """Find a visible gap between an outer punctuation mark and the selected phrase."""
    raw = word.text
    mark = raw[0] if leading else raw[-1]
    if mark.isalnum():
        return 0
    neighbor = raw[1] if leading else raw[-2]
    if not neighbor.isalnum() or mark not in ".,?!:;()[]«»“”\"'":
        raise ValueError("ambiguous phrase boundary")
    ink = np.asarray(image.crop(word.box).convert("L")) < 165
    if not leading:
        ink = ink[:, ::-1]
    height, width = ink.shape
    if mark in ".,":
        # A period can sit below the overhang of the final letter. Isolate
        # just the connected ink in the bottom half near the outer edge.
        ys, xs = np.nonzero(ink)
        edge = [(int(x), int(y)) for x, y in zip(xs, ys) if x < 3 and y >= height // 2]
        if not edge:
            raise ValueError("missing punctuation")
        stack = [min(edge)]
        seen = set(stack)
        while stack:
            x, y = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    a, b = x + dx, y + dy
                    if 0 <= a < width and 0 <= b < height and ink[b, a] and (a, b) not in seen:
                        stack.append((a, b))
                        seen.add((a, b))
        end = max(x for x, _ in seen) + 1
        if end > min(height // 2, width // 2) or min(y for _, y in seen) < height // 3:
            raise ValueError("punctuation touches a letter")
        return end
    runs = spans(ink.any(axis=0), 0)
    if len(runs) < 2:
        raise ValueError("no visible punctuation gap")
    for i, (_, end) in enumerate(runs[:-1]):
        start = runs[i + 1][0]
        if start > height or start > width / 2:
            break
        # Curly quotes can have two separate strokes above the baseline.
        if mark in '“”"' and not ink[height // 2 :, start : runs[i + 1][1]].any():
            continue
        return (start + end + 1) // 2
    raise ValueError("punctuation boundary not confirmed")


def phrase_edges(image, move, span):
    if len(span) < 2:
        return move, span
    left = inset(image, span[0], True)
    right = inset(image, span[-1], False)
    if not left and not right:
        return move, span
    move = dict(move, x=move["x"] + left, x2=move["x2"] - right)
    span = list(span)
    span[0] = replace(span[0], box=(move["x"], *span[0].box[1:]))
    span[-1] = replace(span[-1], box=(*span[-1].box[:2], move["x2"], span[-1].box[3]))
    return move, span


def clusters(points):
    out = []
    for p in points:
        if not out or p > out[-1] + 2:
            out.append(p)
        else:
            out[-1] = p
    return out


def grid(image):
    """Measure a rectangular grid from intersecting dark lines on a light page."""
    gray = image.convert("L")
    w, h = image.size
    binary = gray.point(lambda x: 255 if x < 238 else 0)
    # Ignore the surrounding desktop. Look for long internal rules flanked by white.
    runs = []
    for y in range(h // 8, 9 * h // 10):
        row = binary.crop((0, y, w, y + 1)).tobytes()
        for m in re.finditer(rb"\x00{4}(\xff{120,})\x00{4}", row):
            left, right = m.span(1)
            if right - left > w * 0.22:
                runs.append((y, left, right))
    for y, left, right in runs:
        horizontal = clusters(
            [v for v, a, b in runs if abs(left - a) < 4 and abs(right - b) < 4 and v >= y]
        )
        if len(horizontal) < 3:
            continue
        top, bottom = horizontal[0], horizontal[-1]
        if bottom - top < 12:
            continue
        area = binary.crop((left - 2, top, right + 2, bottom))
        vertical = clusters(
            [
                x
                for x in range(area.width)
                if area.crop((x, 0, x + 1, area.height)).histogram()[255] > 0.85 * area.height
            ]
        )
        if len(vertical) >= 3 and vertical[0] < 6 and vertical[-1] > area.width - 7:
            return len(horizontal) - 1, len(vertical) - 1
    return None


def formatting_controls(image, reader):
    """Require the style and table menus together, outside the document surface."""
    panel = surface(np.asarray(image.convert("L")))
    if panel is None or panel[1] < 40:
        return False
    toolbar = reader(image, (0, 0, min(image.width, 920), min(panel[1], 80)))
    for row in lines([w for w in toolbar if w.confidence >= 55]):
        labels = set(row.casefold().split())
        if {"format", "styles", "table"} <= labels or {
            "formater",
            "typografier",
            "tabel",
        } <= labels:
            return True
    return False


def table_panel(before, after, reader):
    """Check that the newly visible window actually contains both dimension fields."""
    if before.size != after.size:
        return False
    changed_pixels = np.asarray(ImageChops.difference(before, after).convert("L")) > 42
    bounds = []
    for axis in (0, 1):
        intervals = spans(changed_pixels.sum(axis=axis) > 45, 24)
        if not intervals:
            return False
        lo, hi = max(intervals, key=lambda pair: pair[1] - pair[0])
        if hi - lo < 130 or hi - lo > after.size[axis] * 0.75:
            return False
        bounds.append((lo, hi))
    (left, right), (top, bottom) = bounds
    words = reader(
        after,
        (left + 1, top + 1, right - 1, min(top + 159, bottom)),
    )
    columns = [w for w in words if w.text.rstrip(":").casefold() in {"columns", "kolonner"}]
    rows = [w for w in words if w.text.rstrip(":").casefold() in {"rows", "rækker"}]
    return (
        len(columns) == len(rows) == 1
        and columns[0].line == rows[0].line
        and columns[0].box[2] < rows[0].box[0]
    )


def run(
    send,
    post,
    instruction,
    recent,
    row,
    *,
    reader,
    video=None,
    prepared=None,
    cancelled=None,
    memory=None,
    planner=propose,
    verifier=None,
    dialogue=None,
    insertion=None,
):
    start = time.monotonic()

    def elapsed():
        return round((time.monotonic() - start) * 1000)

    def stopped():
        return cancelled is not None and cancelled.is_set()

    def capture():
        frame = video.grab()[0] if video else send(width=1920)
        return frame, decode(frame)

    def pause(reason):
        row["reason"] = reason
        return "interrupted" if stopped() else "paused"

    if stopped():
        return "interrupted"
    frame, image = capture()
    if recent and insertion is not None and not insertion.matches(frame, image):
        row["stale_dictation"] = True
        return pause("recent dictation is no longer current, repeat the edit with a visible target")
    response = instruction
    if TURN.strip() in instruction:
        return pause("invalid turn separator")
    try:
        combined = dialogue.take(response, frame) if dialogue is not None else None
    except ValueError as exc:
        return pause(str(exc))
    if combined:
        instruction = combined
        row["followup"] = True
    if prepared and frame["image"] == prepared[0]:
        words = prepared[1]
        row["prefetched"] = True
    else:
        words = reader(image)
    visible = {
        k for k in re.findall(r"[^\W_]+", instruction.casefold()) if set(k).intersection("æøåöä")
    }
    if visible:
        words = reread(image, words, reader, visible)
    row["read_ms"] = elapsed()
    if stopped():
        return "interrupted"
    steps = planner(post, instruction, recent, image, words, memory)
    row["plan_ms"] = elapsed() - row["read_ms"]
    if stopped():
        return "interrupted"
    row["plan"] = steps
    if isinstance(steps, list) and all(isinstance(s, str) for s in steps):
        keys = {w.casefold() for s in steps if s.startswith("@") for w in s.split()[1:]}
        words = reread(image, words, reader, keys)
    try:
        check(steps, response, recent, words, image.size)
        if combined and "ctrl+F12" not in steps:
            raise ValueError("repeat the entire edit with both dimensions")
    except ValueError as exc:
        return pause(str(exc))
    if verifier and steps not in (["?"], [GRID], ["."]):
        reason = verifier(instruction, steps, row)
        if reason:
            return pause(reason)
    if steps in (["?"], [GRID]):
        message = "Could you clarify the target or change?"
        if steps == [GRID]:
            message = "How many rows and columns?"
            if dialogue is not None:
                dialogue.remember(instruction, frame)
        row["events"].append(
            dict(
                action=dict(op="ask", text=message),
                dispatch=elapsed(),
            )
        )
        return "ask"
    if steps == ["."]:
        return "unchanged"
    if any(key in steps for key in ("ctrl+F12", "ctrl+1", "ctrl+2")) and not formatting_controls(
        image, reader
    ):
        return pause("formatting controls unavailable on this screen")
    if "ctrl+F12" in steps and grid(image):
        return pause("an existing grid prevents verification")
    split = (
        split_boundary(steps[0], words, image.size)
        if "ctrl+F12" in steps and steps[0].startswith("@")
        else None
    )
    first = image
    dialog = False
    mark = None
    for i, step in enumerate(steps):
        if stopped():
            return "interrupted"
        if elapsed() > 30000:
            return pause("command deadline")
        if step.startswith("@"):
            try:
                move, mark = locate(step, words, image.size)
                move, mark = phrase_edges(image, move, mark)
            except ValueError as exc:
                return pause(str(exc))
        else:
            move = basic(step)
        if step.isdecimal() and not dialog:
            return pause("dialog unavailable")
        current, latest = capture()
        if current.get("cursor") != frame.get("cursor") or changed(image, latest):
            return pause("stale screen before input")
        if stopped():
            return "interrupted"
        row["events"].append(dict(action=move, dispatch=elapsed()))
        send(action=move)
        before = image
        delay = (
            0.29
            if step == "ctrl+F12" or (dialog and step == "Return")
            else 0.065
            if move["op"] != "key"
            else 0.042
        )
        # A new paragraph repaints both the document and its surrounding controls.
        # Read the split only after this paint, then revalidate before the next key.
        if step == "Return" and split and not dialog:
            delay = 0.42
        time.sleep(delay)
        frame, image = capture()
        if stopped():
            return "interrupted"
        if move["op"] in ("double", "drag"):
            for _ in range(3):
                if highlight(before, image, mark):
                    break
                time.sleep(0.045)
                frame, image = capture()
            if not highlight(before, image, mark):
                return pause("selection not confirmed")
        elif move["op"] == "type":
            box = mark[0].box
            if i + 1 < len(steps):
                words = reader(image)
            else:
                left, top, right, bottom = box
                words = reader(
                    image,
                    (
                        max(0, left - 4),
                        max(0, top - 5),
                        min(image.width, right + 400),
                        min(image.height, bottom + 5),
                    ),
                    single_line=True,
                )
            if not confirmed(words, box, move["text"]):
                row["inspections"] = row.get("inspections", 0) + 1
                if not confirmed(inspect_line(image, box, reader), box, move["text"]):
                    nearby = [
                        w for w in words if abs(w.box[1] - box[1]) < max(7, (box[3] - box[1]) // 2)
                    ]
                    if not nearby or not confirmed(
                        secondary(image, box_for(nearby, image, 4), move["text"]), box, move["text"]
                    ):
                        return pause("insertion not confirmed")
            if i + 1 < len(steps):
                words = reread(image, words, reader, keys)
            mark = None
        elif step == "Return" and not dialog and split:
            if not split_confirmed(words, reader(image), split, first, image, reader):
                return pause("paragraph break not confirmed")
        elif step == "ctrl+F12":
            dialog = table_panel(before, image, reader)
            if not dialog:
                return pause("table fields not confirmed")
        elif dialog and step == "Return":
            numbers = [int(s) for s in steps if s.isdecimal()]
            actual = grid(image)
            row["grid"] = actual
            if actual != tuple(reversed(numbers)):
                return pause("grid dimensions not confirmed")
            dialog = False
        elif (
            step in ("shift+Down", "shift+End", "ctrl+a")
            and not dialog
            and not changed(before, image)
        ):
            return pause("highlight absent")
        row["completed"] = i + 1
    if steps[-1] == "period":
        # A period can cover fewer pixels than a blinking caret.
        latest = reader(image)
        if not latest or not latest[-1].text.strip("|").endswith("."):
            return pause("punctuation not confirmed")
    elif not changed(first, image):
        return pause("no visible effect")
    return "done"
