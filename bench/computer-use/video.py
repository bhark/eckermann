"""Sample the disposable display during inference, dropping stale plans."""

import base64
import io
import threading
import time

from PIL import Image, ImageChops

from replay import live


def thumbnail(frame):
    image = Image.open(io.BytesIO(base64.b64decode(frame["image"])))
    image.draft("L", (240, 135))
    return image.convert("L").resize((240, 135))


def difference(before, after):
    # Ignore compression noise and a blinking caret. Report screen-relative bounds.
    mask = ImageChops.difference(before, after).point(lambda v: 255 if v > 24 else 0)
    if mask.histogram()[255] < 16:
        return None
    return [round(1000 * v / d) for v, d in zip(mask.getbbox(), (240, 135, 240, 135))]


class Video:
    def __init__(self, send, width, trace, instruction):
        self.send, self.width = send, width
        self.trace, self.instruction = trace, instruction
        self.stop = threading.Event()
        self.enabled = threading.Event()
        self.enabled.set()
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.lock = threading.Lock()
        self.last = None
        self.error = None
        self.captures = 0
        self.changed = 0
        self.latest = None
        self.updated = time.monotonic()

    def grab(self):
        with self.lock:
            if self.error:
                raise self.error
            frame = self.send(width=self.width)
            thumb = thumbnail(frame)
            self.captures += 1
            self.latest = frame
            if self.last is None or difference(self.last, thumb):
                self.last = thumb
                self.updated = time.monotonic()
                self.changed += 1
                if self.trace:
                    live(self.trace.parent, frame, self.instruction)
            return frame, thumb

    def sample(self):
        try:
            while not self.stop.is_set():
                if not self.enabled.wait(0.25):
                    continue
                start = time.monotonic()
                self.grab()
                interval = 1 / 15 if start - self.updated < 0.6 else 0.3
                self.stop.wait(max(0, interval - (time.monotonic() - start)))
        except Exception as exc:
            self.error = exc

    def settle(self, before):
        # Wait briefly for a paint. Verify stability again before dispatch.
        start = time.monotonic()
        while time.monotonic() - start < 0.15:
            time.sleep(0.025)
            if difference(before, self.grab()[1]):
                return

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=1)


def detail(frame, bounds):
    """Provide a native-resolution reading aid for small changed areas."""
    image = Image.open(io.BytesIO(base64.b64decode(frame["image"])))
    x, y, r, b = [v * d // 1000 for v, d in zip(bounds, image.size * 2)]
    rect = max(0, x - 144), max(0, y - 90), min(image.width, r + 144), min(image.height, b + 90)
    if rect[2] - rect[0] > 800 or rect[3] - rect[1] > 540:
        return None
    buf = io.BytesIO()
    image.crop(rect).save(buf, "JPEG", quality=95)
    return dict(image=base64.b64encode(buf.getvalue()).decode())
