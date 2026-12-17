"""Find a light writing surface and isolate text from editor chrome and blinking carets."""

import unicodedata
from contextlib import closing
from dataclasses import replace

import numpy as np
from PIL import Image

from reading import Reader
from workflow_policy import clean_word


def spans(flags, gap):
    indexes = np.flatnonzero(flags)
    if not len(indexes):
        return []
    cuts = np.flatnonzero(np.diff(indexes) > gap + 1)
    return list(
        zip(
            [int(indexes[0]), *(int(i) for i in indexes[cuts + 1])],
            [*(int(i) + 1 for i in indexes[cuts]), int(indexes[-1]) + 1],
        )
    )


def surface(array):
    """Choose the largest near-white panel. Reject tiny or fragmented candidates."""
    h, w = array.shape
    paper = array > 246
    cols = spans(paper.sum(axis=0) > h * 0.2, 10)
    if not cols:
        return None
    left, right = max(cols, key=lambda span: span[1] - span[0])
    if right - left < w * 0.25:
        return None
    # Bridge a shaded active line between two otherwise contiguous writing regions.
    rows = spans(paper[:, left:right].sum(axis=1) > (right - left) * 0.55, 3)
    joined = []
    for y, v in rows:
        if (
            joined
            and y - joined[-1][1] <= 32
            and (array[joined[-1][1] : y, left:right] > 232).mean() > 0.8
        ):
            joined[-1] = joined[-1][0], v
        else:
            joined.append((y, v))
    rows = joined
    if not rows:
        return None
    top, bottom = max(rows, key=lambda span: span[1] - span[0])
    if bottom - top < h * 0.28:
        return None
    return left, top, right, bottom


def caret(array):
    """Identify an isolated, tall dark stroke extending beyond both sides of the glyphs."""
    h, w = array.shape
    if w < 8 or h < 13:
        return None
    # Scan only columns with dark ink and require a single unambiguous stroke.
    dark = array < 65
    xs = np.flatnonzero(dark.sum(axis=0) >= 17)
    if not len(xs):
        return None
    changes = np.diff(dark[:, xs].T.astype(np.int8), axis=1, prepend=np.int8(0), append=np.int8(0))
    indices, starts = np.where(changes == 1)
    ends = np.where(changes == -1)[1]
    result = []
    for i in np.flatnonzero(((ends - starts) >= 17) & ((ends - starts) <= 45)):
        x, y, end = int(xs[indices[i]]), int(starts[i]), int(ends[i])
        if x < 3 or x >= w - 3:
            continue
        if max(min(int(array[v, t]) for t in (x - 3, x + 3)) for v in (y, end - 1)) < 185:
            continue
        if min((array[y:end, x - 2] < 90).mean(), (array[y:end, x + 2] < 90).mean()) > 0.45:
            continue
        result.append((x, y, end))
    if not result or len(result) > 2:
        return None
    x, y, end = result[0]
    if len(result) == 2 and result[1] != (x + 1, y, end):
        return None
    return x, y, x + len(result), end


def prepare(image):
    array = np.asarray(image.convert("L"))
    bounds = surface(array)
    if not bounds:
        return image, None
    x, y, r, b = bounds
    area = array[y:b, x:r]
    pos = caret(area)
    data = None
    if pos:
        left, top, right, bottom = pos
        data = np.array(array)
        data[y + top : y + bottom, x + left : x + right] = 255
    # A thin vertical margin guide can run through text and spoil line segmentation.
    columns = np.flatnonzero((area < 236).mean(axis=0) > 0.94)
    if 0 < len(columns) <= 3:
        if data is None:
            data = np.array(array)
        data[y:b, columns + x] = 255
    return (Image.fromarray(data) if data is not None else image), bounds


class PageReader(Reader):
    def __call__(self, image, bounds=None, *, single_line=False):
        clean, page = prepare(image)
        words = super().__call__(clean, bounds or page, single_line=single_line)
        return [replace(w, text=w.text.strip()) for w in words if w.text.strip()]


def box_for(group, image, padding=3):
    return (
        max(0, min(w.box[0] for w in group) - padding),
        max(0, min(w.box[1] for w in group) - padding),
        min(image.width, max(w.box[2] for w in group) + padding),
        min(image.height, max(w.box[3] for w in group) + padding),
    )


def secondary(image, bounds, text):
    # A second language gets a vote only on its own diacritics, on demand.
    lower = text.casefold()
    lang = (
        "swe"
        if set(lower).intersection("öä")
        else "dan"
        if set(lower).intersection("æøå")
        else None
    )
    if not lang:
        return []
    try:
        with closing(PageReader(lang)) as other:
            return other(image, bounds, single_line=True)
    except RuntimeError:
        return []


def plain(token):
    return "".join(
        c for c in unicodedata.normalize("NFD", token.casefold()) if not unicodedata.combining(c)
    )


def variants(token):
    # OCR in a second language must independently confirm the exact spelling
    # at this position. These forms only choose lines for that extra read.
    text = plain(token)
    forms = {text.replace("æ", "ae").replace("ø", v) for v in ("o", "e")}
    if "å" in token:
        forms.add(token.replace("å", "&"))
    return forms


def reread(image, words, reader, keys):
    """Raise weak confidence only for the same text at the same place in a second reading."""
    weak = {
        w.line
        for w in words
        if w.confidence < 55 and w.text.strip(",.;:!?()[]|").casefold() in keys
    }
    accents = {v for k in keys for v in variants(k) if v != k}
    disputed = {
        w.line for w in words if clean_word(w.text) in accents and clean_word(w.text) not in keys
    }
    updates = {}
    for line in sorted(weak | disputed)[:4]:
        group = [w for w in words if w.line == line]
        box = box_for(group, image, 4)
        other = reader(image, box, single_line=True) if line in weak else []
        if line in disputed:
            other += secondary(image, box, " ".join(sorted(keys)))
        for word in group:
            for new in other:
                if not all(abs(a - b) < 5 for a, b in zip(word.box, new.box)):
                    continue
                if new.text == word.text and new.confidence > word.confidence:
                    updates[word] = replace(word, confidence=new.confidence)
                elif (
                    clean_word(new.text) in keys
                    and new.confidence >= 80
                    and clean_word(word.text) in variants(clean_word(new.text))
                ):
                    updates[word] = replace(word, text=new.text, confidence=new.confidence)
    return [updates.get(w, w) for w in words]
