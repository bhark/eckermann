"""One short-lived clarification, bound to the same display and the same speaker turn."""

import re
import time

GRID = "?grid"
TURN = " ↪ "
NUMBERS = set(
    "2 3 4 5 6 7 8 9 two three four five six seven eight nine to tre fire fem seks syv otte ni".split()
)
FIELDS = set("columns column rows row cols rækker række kolonner kolonne spalter".split())
FILLERS = set("and by with please og med tak".split())


def dimensions_only(text):
    """Only let a bare pair of fields answer a pending question."""
    if not re.fullmatch(r"[\w,.!?\s]+", text):
        return False
    tokens = re.findall(r"\w+", text.casefold())
    return (
        len(tokens) <= 9
        and set(tokens) <= NUMBERS | FIELDS | FILLERS
        and sum(t in NUMBERS for t in tokens) == 2
        and sum(t in FIELDS for t in tokens) == 2
    )


def same_screen(before, frame, image=None):
    """Require the same pixels and pointer, tolerating one solid blinking caret."""
    if before.get("cursor") != frame.get("cursor"):
        return False
    if before["image"] == frame["image"]:
        return True
    from PIL import ImageChops

    from reading import decode

    old = decode(before)
    if image is None:
        image = decode(frame)
    if old.size != image.size:
        return False
    delta = ImageChops.difference(old, image).convert("L").point(lambda x: 255 if x > 42 else 0)
    box = delta.getbbox()
    if not box:
        return False
    x, y, right, bottom = box
    return (
        right - x <= 2
        and 10 <= bottom - y <= 44
        and delta.histogram()[255] == (right - x) * (bottom - y)
    )


class Clarification:
    def __init__(self):
        self.clear()

    def clear(self):
        self.previous = None

    def remember(self, request, frame):
        self.previous = time.monotonic(), frame, request

    def take(self, answer, frame):
        previous, self.previous = self.previous, None
        if not previous or not dimensions_only(answer):
            return None
        timestamp, screen, request = previous
        if time.monotonic() - timestamp > 30 or not same_screen(screen, frame):
            raise ValueError("the screen changed or the question expired, repeat the whole command")
        return request + TURN + answer
