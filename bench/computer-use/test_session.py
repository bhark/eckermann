"""Regression cases for learning, recording and interruptible command input."""

import os
import queue
import subprocess
import threading
import time
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

from demonstrations import example
from desktop import desktop
from evaluation import FRESH, violations
from policy import samples
from session import Gesture, Interrupted, Operator, Window, guarded
from video import Video


class Switching(unittest.TestCase):
    def test_tap_and_hold(self):
        g = Gesture()
        self.assertIsNone(g.down(0))
        self.assertEqual(g.up(0.05), "start")
        self.assertEqual(g.down(1), "down")
        self.assertIsNone(g.down(1.2))
        self.assertTrue(g.held(1.4))
        self.assertEqual(g.up(1.5), "release")
        self.assertTrue(g.active)
        self.assertEqual(g.down(2), "down")
        self.assertEqual(g.up(2.1), "stop")
        self.assertFalse(g.active)
        self.assertIsNone(g.up(2.3))

    def test_lost_focus(self):
        g = Gesture()
        g.down(0)
        g.up(1)
        g.down(2)
        g.abort()
        self.assertFalse(g.held(3))
        self.assertIsNone(g.up(4))

    def test_cancel_before_dispatch(self):
        token = threading.Event()
        send = Mock()
        guarded_send = guarded(send, token)
        token.set()
        with self.assertRaises(Interrupted):
            guarded_send(action={"op": "click"})
        send.assert_not_called()

    @unittest.skipUnless(os.getenv("LAB_MODEL"), "requires CUDA and a trained adapter")
    def test_edit_with_resident_controller(self):
        events = queue.Queue()
        with (
            desktop(dict(app="pad", doc=""), subprocess.DEVNULL) as send,
            Video(send, 960, None, "") as video,
        ):
            operator = Operator(send, video, events, "policy-mixed-1", "CUDA0")
            try:
                token = threading.Event()
                for phrase in ("Kære Mette.", "Tak for brevet."):
                    operator.jobs.put(("dictation", phrase, token))
                operator.jobs.put(("command", "Fortryd det jeg lige dikterede.", token))
                self.assertEqual(events.get(timeout=20)["kind"], "status")
                self.assertEqual(events.get(timeout=20)["kind"], "result")
                self.assertEqual(send(observe="pad")["doc"], "Kære Mette.")
            finally:
                operator.close()

    def test_resume_after_command(self):
        @contextmanager
        def model(*unused):
            yield Mock(), 0, 0

        events = queue.Queue()
        started = threading.Event()
        resume = threading.Event()
        send = Mock()

        def run(*unused, **kwargs):
            started.set()
            resume.wait(2)
            return "done"

        with patch("session.server", model), patch("session.play", run):
            operator = Operator(send, None, events, "tiny", "cpu")
            try:
                operator.jobs.put(("command", "edit", threading.Event()))
                self.assertTrue(started.wait(1))
                operator.jobs.put(("dictation", "next", threading.Event()))
                send.assert_not_called()
                resume.set()
                events.get(timeout=2)
                events.get(timeout=2)
                for _ in range(50):
                    if send.called:
                        break
                    time.sleep(0.01)
                send.assert_called_once_with(action={"op": "type", "text": "next"})
            finally:
                operator.close()

    @unittest.skipUnless(os.getenv("LAB_WINDOW"), "requires an isolated display")
    def test_window(self):
        import tkinter as tk

        root = tk.Tk()
        messages = []
        args = SimpleNamespace(model="tiny", key="F2", device="cpu", hold_ms=300)
        with patch("session.Operator"):
            ui = Window(
                root,
                args,
                Mock(),
                SimpleNamespace(latest=None, enabled=threading.Event()),
                messages.append,
                queue.Queue(),
            )
            ui.receive(dict(kind="ready"))
            root.update()
            root.focus_force()
            root.update()
            for duration in (0.01, 0.34, 0.01):
                root.event_generate("<KeyPress-F2>")
                root.update()
                time.sleep(duration)
                root.event_generate("<KeyRelease-F2>")
                root.update()
            self.assertEqual(messages, ["start", "down", "release", "down", "stop"])
            ui.operator.jobs.put.reset_mock()
            ui.receive(dict(kind="command", text="late command", id=1, turn=1))
            ui.receive(dict(kind="dictation", text="old session", id=0, turn=2))
            ui.operator.jobs.put.assert_not_called()
            root.destroy()


class Learning(unittest.TestCase):
    def test_demo_has_no_future_data(self):
        record = example(8)
        record["goal"] = "secret"
        steps = list(samples(record))
        self.assertTrue(all("secret" not in p for p, _ in steps))
        self.assertEqual(steps[-1][1], dict(op="done"))
        self.assertNotIn("ctrl+z", steps[0][0])

    def test_new_suite(self):
        self.assertEqual(len(FRESH), 120)
        self.assertTrue(all(case.en and case.da for case in FRESH.values()))
        self.assertTrue(
            all("actions" not in c.spec and "goal" not in c.spec for c in FRESH.values())
        )
        a = dict(dispatch=1, action=dict(op="key", key="ctrl+z"))
        self.assertTrue(violations([a, a], FRESH["fresh-recent00"]))
        self.assertTrue(violations([a], FRESH["fresh-recovery00"]))
        self.assertFalse(violations([a], FRESH["fresh-recent00"]))
