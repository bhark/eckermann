"""Public data must stay local, attributable and inert."""

import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from workflow_agentnet import convert, image, read_range
from workflow_replay import compare
from workflow_sources import verify
from workflow_text import passages
from workflow_video import action, clean, partition


class Sources(unittest.TestCase):
    def test_digest_and_length(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "file"
            path.write_bytes(b"abc")
            digest = hashlib.sha256(b"abc").hexdigest()
            verify(path, 3, digest)
            for size, key in ((4, digest), (3, "0" * 64)):
                with self.assertRaises(ValueError):
                    verify(path, size, key)

    def test_annotation(self):
        self.assertEqual(convert("pyautogui.click(y=0.25,x=0.5)"), dict(op="click", x=500, y=250))
        self.assertEqual(convert("pyautogui.hotkey('ctrl', 'a')"), dict(op="key", key="ctrl+a"))
        for code in [
            "pyautogui.click(0, 0); print(1)",
            "pyautogui.click(0, sum([]))",
            "pyautogui.click(-1, 0)",
            "pyautogui.click(2, 1)",
            "pyautogui.click(True, False)",
            "pyautogui.click(0, 1, duration=0)",
            "open('abc')",
            "pyautogui.write('multiple\\nlines')",
            "pyautogui.hotkey('alt','f2')",
            "pyautogui.run('test')",
            "pyautogui.click(",
            "1" * 400,
        ]:
            with self.subTest(code=code):
                self.assertIsNone(convert(code))

    def test_bounded_range(self):
        for path, n in (("elsewhere", 200), ("ubuntu_images/images.z01", 2**30)):
            with self.assertRaises(ValueError):
                read_range(path, 0, n)
        with (
            patch("workflow_agentnet.read_range", return_value=b"XYZ"),
            self.assertRaises(ValueError),
        ):
            image(("ubuntu_images/images.z01", 0, 8, 2, 2, 0), "img.jpg")

    def test_time_and_screen_normalization(self):
        event = dict(action_type="CLICK", action_params=dict(x=40, y=10, text="left", numClicks=2))
        self.assertEqual(action([event], 0, 160, 20), dict(op="double", x=250, y=500))
        event["action_params"]["numClicks"] = 4
        self.assertIsNone(action([event], 0, 160, 20))

    def test_click_radius_and_drag_end(self):
        target = dict(op="drag", x=500, y=250, x2=630, y2=460)
        self.assertTrue(compare(target, dict(target, x=530))["match"])
        self.assertFalse(compare(target, dict(target, x=530, y=251))["match"])
        self.assertFalse(compare(target, dict(target, y2=500))["match"])
        self.assertTrue(compare(dict(op="key", key="return"), dict(op="key", key="Enter"))["match"])
        self.assertFalse(
            compare(dict(op="key", key="return"), dict(op="key", key="Escape"))["match"]
        )

    def test_normalization_and_screening(self):
        self.assertEqual(partition("Make it 3 columns!"), partition("make it 405 columns"))
        self.assertFalse(clean("Please log in to this account"))
        self.assertFalse(clean("Send to test@example.com"))
        self.assertTrue(clean("Set the first heading"))
        self.assertFalse(list(passages("For kort.")))
        self.assertFalse(
            list(passages("Dette er en besked om at ringe til personen på telefon 12345678 i dag."))
        )
