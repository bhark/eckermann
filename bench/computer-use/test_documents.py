"""Regression tests for screen reading, planning and command verification."""

import json
import os
import queue
import subprocess
import threading
import unittest
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from agent import objectives
from desktop import desktop
from document_control import execute, inspect_line, selected, validate_steps
from document_trials import probes
from lab import play
from reading import Reader, Word, parse, region, resolve, url
from session import Operator, Window
from speech_check import edits, norm
from video import Video


def screenshot(image, x=0):
    return {"image": url(image).split(",")[1], "cursor": [x, 0]}


class Documents(unittest.TestCase):
    def setUp(self):
        self.word = Word("Aarhus", (60, 30, 120, 45), 90, (1, 1, 1))
        self.select = dict(op="double", word="Aarhus", nth=0)
        self.write = dict(op="type", text="Odense")
        self.before = Image.new("RGB", (200, 100), "white")
        self.after = self.before.copy()
        self.after.paste("blue", self.word.box)
        self.row = {"events": []}
        self.plan = {"steps": [self.select, self.write]}

    def test_offsets_and_screen_coordinates(self):
        words = parse("5\t1\t1\t1\t1\t1\t10\t20\t60\t15\t90\tAarhus\n", 50, 10)
        click, word = resolve(words, self.select, self.before.size)
        self.assertEqual(word.box, self.word.box)
        self.assertEqual(click, dict(op="double", x=864, y=405))
        self.assertEqual(
            region(Image.new("RGB", (1920, 1080)), (1000, 1000)), (1024, 568, 1920, 1080)
        )

    def test_duplicate_and_confidence(self):
        other = Word("Aarhus.", (70, 50, 130, 65), 85, (1, 1, 2))
        words = [self.word, other]
        for n in (0, -1, True, 3):
            with self.assertRaises(ValueError):
                resolve(words, dict(self.select, nth=n), self.before.size)
        self.assertIs(resolve(words, dict(self.select, nth=2), self.before.size)[1], other)
        with self.assertRaises(ValueError):
            resolve([Word("Aarhus", self.word.box, 15, ())], self.select, self.before.size)

    def test_validate_entire_plan(self):
        for bad in (
            [self.write],
            [self.select, self.write, self.select, self.write],
            [self.select, dict(op="type", text="invented")],
            [self.select, self.write, dict(self.select, word="missing")],
        ):
            with self.assertRaises(ValueError):
                validate_steps(dict(steps=bad), "Aarhus to Odense", [self.word], self.before.size)

    def test_cursor_limits_inspection_only_when_taller_than_glyphs(self):
        for top, bottom, expected in [(30, 45, 200), (26, 49, 121)]:
            screen = self.before.copy()
            screen.paste("black", (121, top, 122, bottom))
            reader = Mock()
            inspect_line(screen, self.word.box, reader)
            self.assertEqual(reader.call_args.args[1][2], expected)
            self.assertTrue(reader.call_args.kwargs["single_line"])

    def test_selection_requires_local_change(self):
        self.assertFalse(selected(self.before, self.before, self.word.box))
        self.assertFalse(selected(self.before, Image.new("RGB", self.before.size), self.word.box))
        self.assertTrue(selected(self.before, self.after, self.word.box))

    def simulate(self, frames, **kwargs):
        it = iter(frames)
        self.actions = []

        def send(**request):
            if "action" in request:
                self.actions.append(request["action"])
            else:
                return next(it)

        with (
            patch("document_control.time.sleep"),
            patch("document_control.propose", return_value=self.plan),
        ):
            return execute(
                send,
                None,
                "Aarhus to Odense",
                self.row,
                reader=lambda *a, **k: [self.word],
                **kwargs,
            )

    def test_pointer_moved(self):
        self.assertEqual(
            self.simulate([screenshot(self.before), screenshot(self.before, 50)]), "paused"
        )
        self.assertFalse(self.actions)

    def test_no_highlight(self):
        self.assertEqual(self.simulate([screenshot(self.before)] * 6), "paused")
        self.assertEqual([a["op"] for a in self.actions], ["double"])

    def test_stale_selection(self):
        b = screenshot(self.before)
        self.assertEqual(self.simulate([b, b, screenshot(self.after), b]), "paused")
        self.assertEqual([a["op"] for a in self.actions], ["double"])

    def test_partial_plan_blocks_every_input(self):
        send = Mock(return_value=screenshot(self.before))
        with patch("document_control.propose", return_value=self.plan):
            outcome = execute(
                send,
                None,
                "Aarhus to Odense. Select Odense.",
                self.row,
                reader=lambda im: [self.word],
                check_parts=True,
            )
        self.assertEqual(outcome, "paused")
        self.assertEqual(self.row["events"], [])
        send.assert_called_once_with(width=1920)

    def test_reuse_only_identical_screen(self):
        frame = screenshot(self.before)
        for previous, n in [(frame, 0), (screenshot(self.after), 1)]:
            reader = Mock(return_value=[self.word])
            with patch(
                "document_control.propose",
                return_value=dict(steps=[dict(op="ask", text="Which word?")]),
            ):
                outcome = execute(
                    Mock(return_value=frame),
                    None,
                    "select",
                    self.row,
                    reader=reader,
                    prepared=(previous["image"], [self.word]),
                )
            self.assertEqual(outcome, "ask")
            self.assertEqual(reader.call_count, n)

    def test_no_blind_retry(self):
        b = screenshot(self.before)
        h = screenshot(self.after)
        self.assertEqual(self.simulate([b, b, h, h, b]), "paused")
        self.assertEqual(self.row["inspections"], 1)
        self.assertEqual([a["op"] for a in self.actions], ["double", "type"])

    def test_cancelled(self):
        token = threading.Event()
        token.set()
        self.assertEqual(self.simulate([screenshot(self.before)], cancelled=token), "interrupted")
        self.assertFalse(self.actions)

    def test_inspect_is_bounded(self):
        send = Mock(return_value=screenshot(self.before))
        request = dict(steps=[dict(op="inspect", x=333, y=670)])
        with patch("document_control.propose", return_value=request) as model:
            self.assertEqual(
                execute(
                    send,
                    None,
                    "select Aarhus",
                    self.row,
                    reader=lambda image: [self.word],
                    inspect=True,
                ),
                "paused",
            )
        self.assertEqual(model.call_count, 2)
        self.assertEqual(model.call_args.args[2].size, (896, 768))
        send.assert_called_once_with(width=1920)

    @unittest.skipUnless(os.getenv("LAB_DESKTOP"), "requires an isolated guest")
    def test_resident_reader_on_real_selection(self):
        page, _, text, expected = next(x for x in probes(0) if x[1]["kind"] == "select")
        step = dict(self.select, word=expected["selection"])
        with (
            desktop(page, subprocess.DEVNULL) as send,
            closing(Reader()) as reader,
            patch("document_control.propose", return_value=dict(steps=[step])),
        ):
            self.assertEqual(execute(send, None, text, self.row, reader=reader), "done", self.row)
            self.assertEqual(send(observe="pad"), expected)

    @unittest.skipUnless(os.getenv("LAB_PAGES"), "requires CUDA and the expanded document adapter")
    def test_document_operator(self):
        page, _, text, expected = next(probes(0))
        events = queue.Queue()
        with desktop(page, subprocess.DEVNULL) as send, Video(send, 1920, None, "") as video:
            operator = Operator(send, video, events, "policy-pages-10000-1", "CUDA0")
            try:
                token = threading.Event()
                operator.jobs.put(("warm", "", token))
                operator.jobs.put(("preview", text, token))
                operator.jobs.put(("command", text, token))
                self.assertEqual((event := events.get(timeout=20))["kind"], "status", event)
                self.assertEqual((event := events.get(timeout=20))["kind"], "result", event)
                self.assertEqual(send(observe="pad"), expected)
            finally:
                operator.close()


class Planning(unittest.TestCase):
    def test_bad_goals(self):
        for goals in [[], ["a", "a"], ["a", " "], ["a", 3]]:
            post = Mock(
                return_value=dict(
                    choices=[dict(message=dict(content=json.dumps(dict(goals=goals))))]
                )
            )
            with self.assertRaises(ValueError):
                objectives(post, "task", "", dict(image=""))

    def test_stages(self):
        args = SimpleNamespace(mode="stages", width=960, frames=1, interactive=False, detail=False)
        row = {"events": []}
        send = Mock(return_value=dict(image=""))
        actions = [
            [dict(op="key", key="ctrl+a")],
            [dict(op="done")],
            [dict(op="type", text="Ok")],
            [dict(op="done")],
        ]
        with (
            patch("lab.objectives", return_value=["select", "replace"]) as planner,
            patch("lab.plan", side_effect=actions) as control,
            patch("lab.time.sleep"),
        ):
            self.assertEqual(
                play(send, args, None, None, "select and replace", "", None, row), "done"
            )
        self.assertEqual(planner.call_count, 1)
        self.assertNotIn("goals", row)
        self.assertEqual([e["stage"] for e in row["events"]], [0, 0, 1, 1])
        self.assertEqual(control.call_args_list[2].args[1]["actions"], [])
        self.assertEqual(control.call_args_list[2].args[1]["instruction"], "replace")

    def test_speech_disagreement_blocks_input(self):
        window = Window.__new__(Window)
        window.args = SimpleNamespace(lang="da", speech_floor=0.0)
        window.turn = 1
        window.token = threading.Event()
        window.operator = SimpleNamespace(jobs=queue.Queue())
        window.detail = Mock()
        window.receive(dict(kind="command", turn=1, text="Ret Paris", alternative="Ret Madrid"))
        self.assertEqual(window.operator.jobs.get_nowait()[0], "uncertain")
        window.receive(dict(kind="command", turn=1, text="Ret Paris", alternative="Ret Paris."))
        self.assertEqual(window.operator.jobs.get_nowait()[0], "command")
        self.assertEqual(edits(norm("Ét to tre."), norm("ét, tre")), 1)
