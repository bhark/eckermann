"""Run unit tests anywhere with the lab dependencies. Set LAB_DESKTOP=1 for isolation tests."""

import json
import os
import signal
import threading
import time
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from agent import plan, validate
from cases import CASES, HELD
from desktop import desktop
from lab import deadline, play, route
from video import difference


class Tests(unittest.TestCase):
    def test_corpus(self):
        self.assertEqual(
            Counter(c.category for c in CASES.values()),
            dict(basic=10, edit=15, format=10, compound=10, desktop=10, recovery=5),
        )
        self.assertEqual(len(HELD), 20)
        self.assertTrue(HELD < CASES.keys())
        for case in CASES.values():
            self.assertTrue(case.en and case.da)
            self.assertFalse(case.score(case.expected, "loop"))
            self.assertFalse(case.score(case.expected, "done" if case.ask else "ask"))

    def test_protocol(self):
        for action in (
            None,
            {},
            {"op": "shell"},
            {"op": "done", "text": "ok"},
            {"op": "click", "x": True, "y": 1},
            {"op": "click", "x": 0, "y": 1001},
            {"op": "scroll", "x": 1, "y": 1, "amount": 0},
            {"op": "type", "text": "\0"},
            {"op": "key", "key": "CTRL+Alt+t"},
            {"op": "key", "key": "alt+F2"},
            {"op": "key", "key": "-x"},
            {"op": "key", "key": "Tab Return"},
        ):
            with self.assertRaises(ValueError):
                validate(action)
        self.assertEqual(validate(dict(op="key", key="Shift+enter"))["key"], "shift+Return")
        self.assertEqual(
            validate(dict(op="drag", x=0, y=0, x2=1000, y2=1000)),
            dict(op="drag", x=0, y=0, x2=1919, y2=1079),
        )

    def test_plan_rejects_bad_tail_before_input(self):
        def post(path, payload):
            message = dict(content=json.dumps([dict(op="done"), dict(op="bad")]))
            return dict(choices=[dict(message=message)])

        with self.assertRaises(ValueError):
            plan(post, {}, [{"image": "a"}], "judge")

    def test_decision_threshold(self):
        def post(path, payload):
            return dict(answers=dict(next=dict(choice="continue", confidence=0.81)))

        pending = [dict(op="key", key="ctrl+z")]
        frame = dict(image="")
        self.assertIsNone(route(post, {}, frame, pending, "judge", 0.85)[0])
        self.assertEqual(route(post, {}, frame, pending, "judge", 0.8)[0]["key"], "ctrl+z")
        self.assertFalse(pending)


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(
            mode="solo", width=960, frames=1, interactive=False, detail=False
        )
        self.row = {"events": []}
        self.send = Mock(return_value={"image": "a"})

    def test_deadline(self):
        with self.assertRaises(TimeoutError), deadline(0.02):
            time.sleep(0.1)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))

    def test_stale_action_is_discarded(self):
        before = Image.new("L", (240, 135))
        after = before.copy()
        after.putpixel((0, 0), 255)
        self.assertIsNone(difference(before, after))
        after.paste(255, (0, 0, 24, 27))
        self.assertEqual(difference(before, after), [0, 0, 100, 200])
        video = Mock()
        video.grab.side_effect = [(dict(image="a"), im) for im in [before, after, after, after]]
        with patch("lab.plan", side_effect=[[dict(op="key", key="Delete")], [dict(op="done")]]):
            self.assertEqual(
                play(self.send, self.args, None, None, "command", "", None, self.row, video=video),
                "done",
            )
        self.send.assert_not_called()
        self.assertTrue(self.row["events"][0]["stale"])

    def test_no_grader_information(self):
        def post(path, payload):
            message = payload["messages"][-1]
            state = json.loads(message["content"][-1]["text"])
            self.assertEqual(
                set(state), {"instruction", "last_dictation", "actions", "observations"}
            )
            self.assertEqual(state["last_dictation"], "recent")
            return dict(choices=[dict(message=dict(content='{"op":"ask","text":"Which one?"}'))])

        self.assertEqual(
            play(self.send, self.args, post, None, "task", "recent", None, self.row), "ask"
        )
        self.send.assert_called_once_with(width=960)

    def test_preview_requires_identical_observation(self):
        self.send.return_value = dict(image="a", cursor=[21, 22])
        proposal = ("a", [20, 22], dict(op="key", key="Delete"))
        with patch("lab.plan", return_value=[dict(op="done")]) as planner:
            outcome = play(
                self.send, self.args, None, None, "command", "", None, self.row, proposal=proposal
            )
        self.assertEqual(outcome, "done")
        planner.assert_called_once()
        self.send.assert_called_once_with(width=960)

    def test_transition_verifier_pauses(self):
        self.args.mode = "verify"
        self.args.threshold = 0.85
        verifier = Mock(return_value=("incorrect", 0.98))
        with patch("lab.plan", return_value=[dict(op="key", key="Return")]) as planner:
            outcome = play(self.send, self.args, None, verifier, "command", "", None, self.row)
        self.assertEqual(outcome, "paused")
        verifier.assert_called_once()
        planner.assert_called_once()

    def test_check_before_dispatch(self):
        self.args.mode = "guard"
        self.args.threshold = 0.85
        for answer in (("incorrect", 0.96), ("progress", 0.84)):
            self.send.reset_mock()
            check = Mock(return_value=answer)
            with patch("lab.plan", return_value=[dict(op="key", key="ctrl+z")]):
                result = play(
                    self.send, self.args, None, check, "leave this alone", "", None, self.row
                )
            self.assertEqual(result, "paused")
            self.assertTrue(self.row["events"][-1]["blocked"])
            self.assertNotIn("dispatch", self.row["events"][-1])
            self.send.assert_called_once_with(width=960)
            before, after = check.call_args.args[:2]
            self.assertIs(before, after)

    def test_interruption_after_planning(self):
        token = Mock()
        token.is_set.side_effect = [False, True]
        with patch("lab.plan", return_value=[dict(op="key", key="Delete")]):
            outcome = play(
                self.send, self.args, None, None, "command", "", None, self.row, cancelled=token
            )
        self.assertEqual(outcome, "interrupted")
        self.send.assert_called_once_with(width=960)

    def test_pointer_handoff(self):
        def pointer(send, task, frame, deadline):
            send(action=dict(op="pointer", x=5, y=6, scroll=0))
            return []

        self.args.mode = "pointer"
        with patch("lab.plan", side_effect=[[dict(op="point", text="Click")], [dict(op="done")]]):
            self.assertEqual(
                play(self.send, self.args, None, None, "command", "", None, self.row, pointer),
                "done",
            )
        e = self.row["events"][0]
        self.assertGreaterEqual(e["dispatch"], e["delegated"])

    def test_replay_escapes_instructions(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from replay import replay

        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            row = dict(
                case="basic01",
                lang="en",
                instruction="</script><img src=x>",
                events=[dict(at=5, action=dict(op="click", x=25, y=50))],
            )
            (path / "results.jsonl").write_text(json.dumps(row))
            replay(path)
            html = (path / "replay.html").read_text()
            self.assertNotIn(row["instruction"], html)
            self.assertIn("[2.5, 5.0]", html)

    def test_loop(self):
        with (
            patch("lab.plan", side_effect=lambda *a: [dict(op="click", x=5, y=5)]),
            patch("lab.time.sleep"),
        ):
            self.assertEqual(
                play(self.send, self.args, None, None, "cmd", "", None, self.row), "loop"
            )
        self.assertEqual(sum("action" in c.kwargs for c in self.send.call_args_list), 2)


@unittest.skipUnless(os.getenv("LAB_DESKTOP"), "needs bubblewrap and Xvfb")
class DesktopTests(unittest.TestCase):
    def check(self, key, *actions):
        c = CASES[key]
        with open(os.devnull, "w") as log, desktop(c.spec, log) as send:
            for a in actions:
                send(action=validate(dict(op="key", key=a) if isinstance(a, str) else a))
                time.sleep(0.45)
            self.assertTrue(send(width=960)["image"])
            self.assertEqual(send(observe=c.spec["app"]), c.expected)

    def test_undo(self):
        self.check("edit01", "ctrl+z")

    def test_unsaved_buffer_behind_menu_is_not_an_undo(self):
        spec = dict(app="pad", doc="Original", recent=" still here")
        with open(os.devnull, "w") as log, desktop(spec, log) as send:
            send(action=validate(dict(op="key", key="alt+e")))
            time.sleep(0.3)
            try:
                result = send(observe="pad")
            except RuntimeError as err:
                self.assertIn("could not confirm saved text", str(err))
            else:
                self.assertEqual(result["doc"], "Original still here")

    def test_empty_buffer_after_deletion(self):
        spec = dict(app="pad", doc="Original", recent="")
        with open(os.devnull, "w") as log, desktop(spec, log) as send:
            for chord in ("ctrl+a", "BackSpace"):
                send(action=validate(dict(op="key", key=chord)))
            self.assertEqual(send(observe="pad")["doc"], "")

    def test_writer_blank_heading(self):
        spec = dict(app="writer", doc="One paragraph.", recent="")
        with open(os.devnull, "w") as log, desktop(spec, log) as send:
            for chord in ("Return", "ctrl+1"):
                send(action=validate(dict(op="key", key=chord)))
                time.sleep(0.3)
            self.assertEqual(send(observe="writer"), [["One paragraph.", 0], ["", 1]])

    def test_select(self):
        self.check("basic06", "ctrl+a")

    def test_unicode(self):
        self.check("edit04", "ctrl+a", dict(op="type", text="Kære Merete"))

    def test_web(self):
        self.check("basic01", dict(op="click", x=592, y=344))

    def test_files(self):
        self.check("desktop01", "ctrl+shift+n", dict(op="type", text="Archive"), "Return")

    def test_writer(self):
        self.check("format01", "ctrl+Home", "ctrl+1")

    def test_table(self):
        self.check("format07", "ctrl+F12", "Return")

    def test_cancel_during_inference(self):
        times = []

        def interrupt():
            times.append(time.monotonic())
            os.kill(os.getpid(), signal.SIGINT)

        with (
            self.assertRaises(KeyboardInterrupt),
            open(os.devnull, "w") as log,
            desktop(CASES["edit01"].spec, log),
        ):
            threading.Timer(0.04, interrupt).start()
            time.sleep(2)
        print(f"Interrupt to desktop exit {(time.monotonic() - times[0]) * 1000:.1f} ms")
