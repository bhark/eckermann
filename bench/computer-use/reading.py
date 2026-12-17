"""Screen-only reading. Word boxes always refer to the full input frame."""

import base64
import csv
import io
import os
import subprocess as sp
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageFilter, ImageOps


def decode(frame):
    return Image.open(io.BytesIO(base64.b64decode(frame["image"]))).convert("RGB")


def region(image, focus=None):
    """Choose a dense region of text, or centre a view at an explicit screen point."""
    w, h = image.size
    if focus is not None:
        x, y = focus
        left = max(0, min(w - 896, round(x * w / 1000) - 448))
        top = max(0, min(h - 512, round(y * h / 1000) - 256))
        return left, top, min(w, left + 896), min(h, top + 512)
    # Detect small high-contrast strokes, suppressing long solid borders.
    small = ImageOps.grayscale(image.resize((w // 3, h // 3)))
    bright = small.point(lambda p: 255 if p > 175 else 0)
    dark = ImageOps.invert(bright)
    specks = ImageChops.subtract(
        dark, dark.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    )
    box = specks.getbbox()
    if not box:
        return 0, 0, w, h
    x, y, r, b = box
    return max(0, 3 * x - 12), max(0, 3 * y - 12), min(w, 3 * r + 12), min(h, 3 * b + 12)


@dataclass(frozen=True)
class Word:
    text: str
    box: tuple
    confidence: float
    line: tuple

    def point(self, size):
        left, t, r, b = self.box
        return dict(x=round((left + r) * 500 / size[0]), y=round((t + b) * 500 / size[1]))


TSV = "level page_num block_num par_num line_num word_num left top width height conf text".split()


class Reader:
    """One local OCR instance per command worker. Do not retain frame buffers."""

    def __init__(self):
        import tesserocr

        self.api = tesserocr.PyTessBaseAPI(
            path=os.environ["TESSDATA_PREFIX"], lang="eng+dan", psm=6
        )

    def __call__(self, image, bounds=None, *, single_line=False):
        left, top, right, bottom = bounds or region(image)
        try:
            self.api.SetPageSegMode(7 if single_line else 6)
            self.api.SetImage(image.crop((left, top, right, bottom)).convert("L"))
            return parse(self.api.GetTSVText(0), left, top)
        finally:
            self.api.Clear()
            self.api.ClearAdaptiveClassifier()

    def close(self):
        self.api.End()


def read(image, bounds=None, *, single_line=False):
    left, t, r, b = bounds or region(image)
    buf = io.BytesIO()
    image.crop((left, t, r, b)).convert("L").save(buf, "PPM")
    proc = sp.run(
        [
            "tesseract",
            "stdin",
            "stdout",
            "-l",
            "eng+dan",
            "--psm",
            "7" if single_line else "6",
            "tsv",
        ],
        input=buf.getvalue(),
        stdout=sp.PIPE,
        stderr=sp.PIPE,
        timeout=8,
        env=dict(os.environ, OMP_THREAD_LIMIT="1"),
        check=True,
    )
    return parse(proc.stdout.decode(), left, t)


def parse(tsv, left, t):
    words = []
    for row in csv.DictReader(
        io.StringIO(tsv), fieldnames=TSV, delimiter="\t", quoting=csv.QUOTE_NONE
    ):
        if row["level"] != "5" or not row["text"]:
            continue
        x, y = left + int(row["left"]), t + int(row["top"])
        box = (x, y, x + int(row["width"]), y + int(row["height"]))
        words.append(
            Word(
                row["text"],
                box,
                float(row["conf"]),
                tuple(row[k] for k in ("block_num", "par_num", "line_num")),
            )
        )
    return words


def lines(words):
    rows = {}
    for word in words:
        rows.setdefault(word.line, []).append(word.text)
    return [" ".join(row) for row in rows.values()]


def view(image, mode, focus=None):
    if mode == "overview":
        return image.resize((448, 256))
    if mode == "high":
        return image.resize((1344, 768))
    if mode not in ("crop", "ocr"):
        raise ValueError(mode)
    crop = image.crop(region(image, focus))
    canvas = Image.new("RGB", (896, 768), "white")
    canvas.paste(image.resize((448, 256)), (0, 0))
    canvas.paste(ImageOps.contain(crop, (896, 512)), (0, 256))
    return canvas


def url(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def occurrences(words, token):
    return [word for word in words if word.text.strip(".,?!:;()[]").casefold() == token.casefold()]


def resolve(words, action, size):
    from agent import validate

    if set(action) != {"op", "word", "nth"} or action["op"] != "double":
        raise ValueError("invalid word action")
    token, nth = action["word"], action["nth"]
    if (
        not isinstance(token, str)
        or not token.isalnum()
        or len(token) > 64
        or type(nth) is not int
        or not 0 <= nth <= 32
    ):
        raise ValueError("invalid word reference")
    matches = occurrences(words, token)
    if not matches or (not nth and len(matches) != 1) or nth > len(matches):
        raise ValueError("missing or ambiguous word")
    word = matches[max(0, nth - 1)]
    if word.confidence < 55:
        raise ValueError("low recognition confidence")
    return validate(dict(op="double", **word.point(size))), word
