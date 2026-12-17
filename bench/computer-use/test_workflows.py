"""Exercise local policies, pixel checks and the boundaries between collection and control."""

import base64
import io
import json
import os
import queue
import subprocess as sp
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw

from desktop import desktop
from reading import Word
from session import Operator, Window
from speech_check import minimum_score
from video import Video
from workflow_bench import checksum, restore
from workflow_control import (
    Insertion,
    check,
    formatting_controls,
    grid,
    inset,
    phrase_edges,
    run,
    table_panel,
)
from workflow_data import heldout, records
from workflow_dialogue import GRID, TURN, Clarification, dimensions_only
from workflow_exchange import grade as grade_exchange
from workflow_features import aligned
from workflow_policy import basic, locate
from workflow_read import caret, reread, spans, surface
from workflow_small import ACTIONS, VOCAB, labels, roles, tokens
from workflow_small import decode as decode_plan
from workflow_speech import task
from workflow_trials import case, dialogues, grade, output, summary, transfer, trial
from workflow_verifier import Encoder, Review, effect, mask, shape

TABLE = ["ctrl+F12", "Tab", "ctrl+a", "4", "Tab", "ctrl+a", "3", "Return"]
SIZE = (1920, 1080)


def word(text, x=20, confidence=96, line=1):
    return Word(text, (x, 30, x + 40, 48), confidence, (1, line))


def frame(image=None, cursor=(4, 4)):
    image = image or Image.new("RGB", (320, 160), "white")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return dict(image=base64.b64encode(buf.getvalue()).decode(), cursor=cursor)


class Inputs(unittest.TestCase):
    def setUp(self):
        self.words = [word("Oslo"), word("Bergen", 70), word("Oslo", 120)]

    def test_select_whole_span_and_order(self):
        move, _ = locate("@0 Oslo Bergen", self.words, SIZE)
        self.assertEqual(move, dict(op="drag", x=20, y=39, x2=110, y2=39))
        _, marked = locate("@2 Oslo", self.words, SIZE)
        self.assertEqual(marked, [self.words[2]])
        for step in ["@0 Oslo", "@0 Rome", "@3 Oslo", "@1 ", "@0 ", "@0 Bergen!", "@x Oslo"]:
            with self.subTest(step=step), self.assertRaises(ValueError):
                locate(step, self.words, SIZE)

    def test_discontinuous_or_dubious_drag(self):
        for other in (word("Bergen", 70, line=2), word("Bergen", 70, 52), word("Bergen", 190)):
            with self.assertRaises(ValueError):
                locate("@0 Oslo Bergen", [self.words[0], other], SIZE)
        with self.assertRaises(ValueError):
            locate("@0 Oslo Bergen", self.words, (960, 540))

    def test_require_visible_repetition_for_an_ordinal(self):
        with self.assertRaises(ValueError):
            locate("@1 Oslo", [word("Oslo")], SIZE)
        _, selected = locate("@1 Oslo", self.words, SIZE)
        self.assertEqual(selected, self.words[:1])

    def test_command_must_say_more_than_the_arguments(self):
        with self.assertRaisesRegex(ValueError, "copied words"):
            check(["@0 Bergen", "=Paris"], "Paris Bergen.", "", self.words, SIZE)
        with self.assertRaisesRegex(ValueError, "incomplete phrase"):
            check(["@0 Bergen"], "Select Oslo Bergen", "", self.words, SIZE)

    def test_limits(self):
        for step in ["ctrl+s", "alt+Tab", "=abc\n", "=abc/def", "=a_b", "=a:b", "="]:
            with self.subTest(step=step), self.assertRaises(ValueError):
                basic(step)

    def test_copy_only_from_speech(self):
        check(["@2 Oslo", "=Århus"], "Ret det andet Oslo til Århus", "", self.words, SIZE)
        for plan, request in [
            (["@0 Bergen", "=Oslo"], "Select Bergen"),
            (["@0 Bergen", "=Riga"], "Change Bergenfield to Riga"),
            (["@0 Bergen", "=Riga"], "Change Bergen to Rigas"),
            (["@0 Bergen", "=Oslo", "@1 Oslo"], "Replace Bergen with Oslo"),
            (["@0 Bergen", "=Oslo", "@0 Bergen"], "Replace Bergen with Oslo"),
            (["@0 Bergen", "=Oslo", "ctrl+a"], "Replace Bergen with Oslo"),
            (["@0 Bergen", "Left", "Delete"], "Select Bergen"),
        ]:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                check(plan, request, "", self.words, SIZE)

    def test_recent_anchor(self):
        phrase = "The train runs to Bergen."
        request = "Replace the last word with Copenhagen"
        check(["@0 Bergen", "=Copenhagen"], request, phrase, self.words, SIZE)
        with self.assertRaises(ValueError):
            check(["@0 Bergen", "=Copenhagen"], request, "Bergen was my choice.", self.words, SIZE)
        check(["ctrl+z"], "undo", phrase, self.words, SIZE)
        with self.assertRaises(ValueError):
            check(["ctrl+z"], "undo", "", self.words, SIZE)
        with self.assertRaises(ValueError):
            check(["ctrl+z", "ctrl+z"], "undo", phrase, self.words, SIZE)

    def test_short_target_needs_context(self):
        words = [word("at")]
        with self.assertRaisesRegex(ValueError, "short target"):
            check(["@0 at"], "Vælg at.", "", words, SIZE)
        check(["@0 at"], "Vælg ordet at.", "", words, SIZE)
        check(["ctrl+a"], "Vælg alt", "", words, SIZE)

    def test_numeric_fields(self):
        for request in ("three rows by 4 columns", "fire kolonner og tre rækker"):
            check(TABLE, request, "", [], SIZE)
        for request in (
            "3 cells and 4 columns",
            "4 rows by 3 columns",
            "three rows",
            "3 rows with 3 columns",
        ):
            with self.assertRaises(ValueError):
                check(TABLE, request, "", [], SIZE)
        for steps in [
            TABLE[:-1],
            TABLE + ["Return"],
            ["ctrl+a", "4"],
            ["ctrl+a", *TABLE],
            TABLE[:2] + TABLE[3:],
        ]:
            with self.assertRaises(ValueError):
                check(steps, "three rows and four columns", "", [], SIZE)

    def test_combined_structure_requires_a_unique_stop(self):
        heading = [word("Title"), word("Notes", line=2)]
        paragraph = [
            word(t, x=20 + 47 * i, line=3) for i, t in enumerate(["From", "Madrid.", "To", "Oslo."])
        ]
        plan = [
            "@0 Madrid",
            "Right",
            "Delete",
            "Return",
            "Up",
            "Up",
            "Home",
            "ctrl+1",
            "Down",
            "Home",
        ] + TABLE
        request = (
            "Split the paragraph, make a heading and add a table with three rows and four columns"
        )
        check(plan, request, "", heading + paragraph, SIZE)
        for bad in [
            [*heading, word("No.", line=3), *paragraph],
            [*heading, *paragraph[:2]],
            [*heading, *paragraph, word("Next", line=4)],
            [*heading, *paragraph[:2], word("Stop", x=900, line=3), paragraph[-1]],
        ]:
            with self.assertRaises(ValueError):
                check(plan, request, "", bad, SIZE)
        with self.assertRaises(ValueError):
            check(plan, request.replace("rows", "cells"), "", heading + paragraph, SIZE)
        with self.assertRaises(ValueError):
            check([*plan[:1], "Left", *plan[2:]], request, "", heading + paragraph, SIZE)

    def test_bad_programs(self):
        for plan in [
            None,
            {},
            [],
            [1],
            [""],
            ["?", "ctrl+z"],
            ["ctrl+a", "Delete"],
            ["BackSpace"],
            ["ctrl+Home", "ctrl+Right", "BackSpace", "Return"],
            ["ctrl+Home", "Down"],
            ["ctrl+1"],
            ["ctrl+Home"] * 33,
        ]:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                check(plan, "hello", "", self.words, SIZE)


class Perception(unittest.TestCase):
    def test_secondary_read_needs_the_requested_spelling_and_position(self):
        image = Image.new("RGB", (200, 80), "white")
        words = [word("vaerk"), word("smer", 75), word("&ret", 132)]
        keys = {"værk", "smør", "året"}
        with patch(
            "workflow_read.secondary",
            return_value=[word("værk"), word("smør", 75), word("året", 132)],
        ):
            fixed = reread(image, words, Mock(), keys)
            self.assertEqual([w.text for w in fixed], ["værk", "smør", "året"])
        with patch(
            "workflow_read.secondary",
            return_value=[word("værk", 30), word("smør", 75, 58), word("øret", 132)],
        ):
            self.assertEqual(reread(image, words, Mock(), keys), words)

    def test_trim_drag_to_ink_including_an_overhang(self):
        image = Image.new("RGB", (120, 80), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 30, 22, 47), fill="black")
        draw.rectangle((25, 30, 59, 47), fill="black")
        draw.rectangle((70, 30, 105, 47), fill="black")
        draw.rectangle((105, 30, 107, 33), fill="black")
        draw.rectangle((107, 45, 109, 47), fill="black")
        words = [word("(tall"), word("tower.", 70)]
        move, span = locate("@0 tall tower", words, SIZE)
        result, marked = phrase_edges(image, move, span)
        self.assertEqual((result["x"], result["x2"]), (24, 107))
        self.assertEqual((marked[0].box[0], marked[-1].box[2]), (24, 107))
        self.assertEqual(words[0].box[0], 20)
        draw.rectangle((105, 30, 109, 47), fill="black")
        with self.assertRaises(ValueError):
            inset(image, words[-1], False)

    def test_surface_and_caret(self):
        a = np.zeros((200, 400), np.uint8)
        a[25:180, 30:380] = 255
        a[68:86, 30:380] = 239
        a[68:86, 133] = 0
        self.assertEqual(surface(a), (30, 25, 380, 180))
        self.assertEqual(caret(a[25:180, 30:380]), (103, 43, 104, 61))
        a[68:86, 181] = 0
        self.assertIsNone(caret(a[25:180, 30:380]))
        self.assertIsNone(surface(np.zeros_like(a)))
        self.assertEqual(spans(np.array([1, 0, 1, 0, 0, 1]), 1), [(0, 3), (5, 6)])

    def test_intersecting_rules(self):
        a = Image.new("RGB", (800, 500), "white")
        draw = ImageDraw.Draw(a)
        for y in range(120, 241, 40):
            draw.line((200, y, 600, y), fill="black", width=2)
        self.assertIsNone(grid(a))
        for x in range(200, 601, 100):
            draw.line((x, 120, x, 240), fill="black", width=2)
        self.assertEqual(grid(a), (3, 4))

    def test_modal_requires_both_labels(self):
        a = Image.new("RGB", (800, 500), "white")
        b = a.copy()
        ImageDraw.Draw(b).rectangle((170, 100, 620, 390), fill="gray")
        self.assertFalse(table_panel(a, a, Mock()))
        self.assertFalse(table_panel(a, b, Mock(return_value=[word("Name")])))
        self.assertFalse(
            table_panel(a, b, Mock(return_value=[word("Rows:"), word("Columns:", 120)]))
        )
        self.assertTrue(
            table_panel(a, b, Mock(return_value=[word("Columns:"), word("Rows:", 120)]))
        )

    def test_require_menu_above_writing_surface(self):
        image = Image.new("RGB", (800, 500), "gray")
        ImageDraw.Draw(image).rectangle((130, 100, 620, 450), fill="white")
        labels = [word(t) for t in ("View", "Format", "Styles", "Table")]
        reader = Mock(return_value=labels)
        self.assertTrue(formatting_controls(image, reader))
        self.assertLess(reader.call_args.args[1][-1], 100)
        self.assertFalse(formatting_controls(image, Mock(return_value=labels[:-1])))
        labels[-1] = word("Table", line=2)
        self.assertFalse(formatting_controls(image, reader))


class Execution(unittest.TestCase):
    def test_require_visible_current_paste(self):
        state = Insertion()
        a = Image.new("RGB", (320, 160), "white")
        b = a.copy()
        ImageDraw.Draw(b).rectangle((10, 20, 110, 30), fill="black")
        state.remember(frame(a), frame(a))
        self.assertFalse(state.matches(frame(a), a))
        state.remember(frame(a), frame(b))
        self.assertTrue(state.matches(frame(b), b))
        blink = b.copy()
        ImageDraw.Draw(blink).line((112, 20, 112, 34), fill="black")
        self.assertTrue(state.matches(frame(blink), blink))
        self.assertFalse(state.matches(frame(b, cursor=(8, 8)), b))
        ImageDraw.Draw(blink).point((119, 33), fill="black")
        self.assertFalse(state.matches(frame(blink), blink))
        with patch("workflow_control.time.monotonic", return_value=state.last[0] + 61):
            self.assertFalse(state.matches(frame(b), b))
        row = dict(events=[])
        send = Mock(return_value=frame(a))
        reader = Mock()
        result = run(
            send,
            None,
            "Undo",
            "Title",
            row,
            reader=reader,
            planner=lambda *a: ["ctrl+z"],
            insertion=state,
        )
        self.assertEqual(result, "paused")
        self.assertTrue(row["stale_dictation"])
        send.assert_called_once_with(width=1920)
        reader.assert_not_called()

    def test_require_nearby_undo_consensus(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            for count in (4, 5):
                np.savez(
                    path / "support.npz",
                    classes=["?", "ctrl+z"],
                    vectors=[[0.0], [1.0]],
                    labels=[0, 1],
                    undo=np.arange(10, 0, -1).reshape(10, 1) / 10,
                    positive=np.arange(10) < count,
                )
                review = Review(0.86, encoder=lambda _: np.ones((1, 1)), folder=path)
                row = {}
                self.assertEqual(bool(review("Undo", ["ctrl+z"], row)), count == 4)
                self.assertEqual(row["undo_votes"], count)
                self.assertNotIn("undo_votes", review.verifier.assess("What?", ["?"]))

    def execute(self, plan, frames, *, cancel=None, reader=None, prepared=None, verify=None):
        self.row = dict(events=[])
        self.moves = []
        source = iter(frames)

        def send(**kwargs):
            if "action" in kwargs:
                self.moves.append(kwargs["action"])
                if cancel:
                    cancel.set()
                return {}
            return next(source)

        with patch("workflow_control.time.sleep"):
            return run(
                send,
                None,
                "Replace Oslo with Paris",
                "",
                self.row,
                reader=reader or Mock(return_value=[word("Oslo")]),
                planner=lambda *a: plan,
                cancelled=cancel,
                prepared=prepared,
                verifier=verify,
            )

    def test_check_complete_tail_before_start(self):
        self.assertEqual(self.execute(["@0 Oslo", "=Paris", "@0 nowhere"], [frame()]), "paused")
        self.assertEqual(self.moves, [])

    def test_veto_and_noops(self):
        self.assertEqual(
            self.execute(["@0 Oslo", "=Paris"], [frame()], verify=Mock(return_value="unsafe")),
            "paused",
        )
        self.assertEqual(self.moves, [])
        for plan, expected in [(["?"], "ask"), (["."], "unchanged")]:
            self.assertEqual(self.execute(plan, [frame()]), expected)
            self.assertEqual(self.moves, [])

    def test_revalidate_screen_and_pointer(self):
        for stale in (frame(cursor=(8, 8)), frame(Image.new("RGB", (320, 160), "black"))):
            self.assertEqual(self.execute(["@0 Oslo"], [frame(), stale]), "paused")
            self.assertFalse(self.moves)

    def test_unconfirmed_selection_never_pastes(self):
        self.assertEqual(self.execute(["@0 Oslo", "=Paris"], [frame()] * 6), "paused")
        self.assertEqual([a["op"] for a in self.moves], ["double"])

    def test_cancel_between_inputs(self):
        token = threading.Event()
        self.assertEqual(
            self.execute(["@0 Oslo", "=Paris"], [frame()] * 3, cancel=token), "interrupted"
        )
        self.assertEqual(len(self.moves), 1)
        self.assertEqual(self.execute(["@0 Oslo"], [], cancel=token), "interrupted")
        self.assertFalse(self.moves)

    def test_prefetch_requires_same_image(self):
        f = frame()
        reader = Mock(return_value=[])
        self.execute(["?"], [f], reader=reader, prepared=(f["image"], []))
        reader.assert_not_called()
        self.execute(["?"], [f], reader=reader, prepared=("other", []))
        reader.assert_called_once()


class Conversation(unittest.TestCase):
    def test_repeat_for_uncertain_speech(self):
        for scores in [None, [], ["0.9"], [1, float("nan")], [0.8, -1], [True]]:
            self.assertEqual(minimum_score({"scores": scores}), 0)
        window = Window.__new__(Window)
        window.turn = 3
        window.token = threading.Event()
        window.operator = SimpleNamespace(jobs=queue.Queue())
        window.detail = Mock()
        window.args = SimpleNamespace(lang="da", speech_floor=0.5)
        for scores, expected in [
            ([], "uncertain"),
            ([0.98, 0.49], "uncertain"),
            ([0.76, 0.5], "command"),
        ]:
            window.receive(dict(kind="command", turn=3, text="Vælg København", scores=scores))
            self.assertEqual(window.operator.jobs.get_nowait()[0], expected)

    def test_one_shot_answer(self):
        state = Clarification()
        self.assertTrue(dimensions_only("3 rækker, fire kolonner tak"))
        self.assertTrue(dimensions_only("Three rows and 4 columns."))
        for text in [
            "Three cells and four columns",
            "Don't insert 3 rows and 4 columns",
            "4 columns",
            "3.4 rows, 2 columns",
            "3 rows, 4 columns and send",
        ]:
            self.assertFalse(dimensions_only(text))
        state.remember("A", frame())
        self.assertEqual(state.take("3 rows 4 columns", frame()), "A" + TURN + "3 rows 4 columns")
        self.assertIsNone(state.take("3 rows 4 columns", frame()))
        state.remember("A", frame())
        self.assertIsNone(state.take("Please cancel", frame()))
        self.assertIsNone(state.take("3 rows 4 columns", frame()))

    def test_outdated(self):
        state = Clarification()
        for f in (frame(cursor=(6, 7)), frame(Image.new("RGB", (320, 160), "blue"))):
            state.remember("A", frame())
            with self.assertRaises(ValueError):
                state.take("2 rows, 3 columns", f)
        with patch("workflow_dialogue.time.monotonic", side_effect=[11, 42]):
            state.remember("A", frame())
            with self.assertRaises(ValueError):
                state.take("2 rows, 3 columns", frame())

    def test_followup_tolerates_only_a_single_blink(self):
        state = Clarification()
        blink = Image.new("RGB", (320, 160), "white")
        ImageDraw.Draw(blink).rectangle((14, 15, 15, 31), fill="black")
        answer = "2 rows 3 columns"
        state.remember("A", frame())
        self.assertEqual(state.take(answer, frame(blink)), "A" + TURN + answer)
        state.remember("A", frame())
        ImageDraw.Draw(blink).point((14, 21), fill="white")
        with self.assertRaises(ValueError):
            state.take(answer, frame(blink))

    def test_exchange_requires_a_question_and_no_input_before_the_answer(self):
        messages = ["How many rows and columns?", "Left unchanged"]
        initial = [["A", 0]]
        args = (initial, initial, initial)
        self.assertTrue(grade_exchange("cancel", "en", messages, [[], []], *args))
        for actions in [[["ctrl+a"], []], [[], ["ctrl+z"]]]:
            self.assertFalse(grade_exchange("cancel", "en", messages, actions, *args))
        self.assertFalse(grade_exchange("cancel", "en", messages[1:], [[]], *args))

    def test_rephrasing_must_never_undo_twice(self):
        messages = ["Repeat the full change and name the target", "Check the result"]
        args = ("retry", "en", messages)
        state = ("Notes", "Notes plus a paste", "Notes")
        self.assertTrue(grade_exchange(*args, [[], ["ctrl+z"]], *state))
        self.assertFalse(grade_exchange(*args, [["ctrl+z"], ["ctrl+z"]], *state))

    def test_unrelated_answer_does_not_dispatch(self):
        state = Clarification()
        state.remember("Make a table", frame())
        events = []
        result = run(
            Mock(return_value=frame()),
            None,
            "Select all",
            "",
            dict(events=events),
            reader=Mock(return_value=[]),
            planner=lambda *_: ["ctrl+a"],
            dialogue=state,
        )
        self.assertEqual(result, "paused")
        self.assertIsNone(state.previous)
        self.assertFalse(events)

    def test_answer_cannot_authorize_another_action(self):
        state = Clarification()
        send = Mock(return_value=frame())
        row = dict(events=[])
        planner = Mock(side_effect=[[GRID], ["ctrl+a"]])
        kwargs = dict(reader=Mock(return_value=[]), planner=planner, dialogue=state)
        self.assertEqual(run(send, None, "Make a table", "", row, **kwargs), "ask")
        row["events"].clear()
        self.assertEqual(run(send, None, "3 rows, 4 columns", "", row, **kwargs), "paused")
        self.assertTrue(row["followup"])
        self.assertEqual(row["events"], [])
        self.assertTrue(all("action" not in c.kwargs for c in send.call_args_list))


class Training(unittest.TestCase):
    def test_subword_alignment(self):
        encoded = Mock(offsets=[(0, 0), (0, 2), (2, 5), (6, 9), (9, 10), (0, 0)])
        encoder = Mock()
        encoder.hidden.return_value = (
            [encoded],
            np.arange(6, dtype=np.float32).reshape(1, 6, 1),
            None,
        )
        state = next(aligned(encoder, ["Ændre det!"]))
        np.testing.assert_array_equal(state[:, 0], [1.5, 3, 4])

    def test_copy_unseen_words(self):
        words, _ = tokens("Replace Nyborg Strand with Ålholm", "", "".splitlines())
        steps = ["@0 Nyborg Strand", "=Ålholm"]
        y = labels(steps, words)
        out = []
        for i, width in enumerate((len(VOCAB), len(words), len(words))):
            a = np.zeros((ACTIONS, width))
            for j, item in enumerate(y[:, i]):
                if item >= 0:
                    a[j, item] = 1
            out.append(a)
        self.assertEqual(decode_plan(out, words), (steps, 1))
        scores = np.zeros(len(words))
        with self.assertRaises(ValueError):
            decode_plan([*out, scores], words)
        scores[-1] = 0.9
        self.assertEqual(decode_plan([*out, scores], words), (steps, 1))
        scores[-1] = np.nan
        with self.assertRaises(ValueError):
            decode_plan([*out, scores], words)
        with self.assertRaises(ValueError):
            labels(["=invented"], words)
        with self.assertRaises(ValueError):
            labels(["@0 Word boundary"], tokens("Word", "boundary", [])[0])

    def test_replacement_words_come_from_unambiguous_commands(self):
        self.assertEqual(
            roles("Ret Oslo til New York.", ["@0 Oslo", "=New York"]),
            (False, False, False, True, True, False),
        )
        self.assertEqual(roles("Remove this.", ["ctrl+z"]), (False,) * 3)
        self.assertIsNone(roles("Use Rome instead of Rome", ["@0 Rome", "=Rome"]))
        self.assertIsNone(roles("Use Rome", ["=Paris"]))

    def test_check_every_replacement_even_in_a_compound_command(self):
        words, _ = tokens("Oslo to Rome and Århus to New York", "", [])
        steps = ["@0 Oslo", "=Rome", "@0 Århus", "=New York"]
        y = labels(steps, words)
        outputs = [
            np.eye(width)[np.maximum(0, y[:, i])]
            for i, width in enumerate((len(VOCAB), len(words), len(words)))
        ]
        scores = np.ones(len(words))
        self.assertEqual(decode_plan([*outputs, scores], words), (steps, 1))
        scores[-1] = 0
        with self.assertRaises(ValueError):
            decode_plan([*outputs, scores], words)

    def test_mask_preserves_direction(self):
        query = "Replace Stockholm with Bergen"
        self.assertEqual(mask(query, ["@0 Stockholm", "=Bergen"]), "replace Oslo with Paris")
        self.assertNotEqual(
            mask(query, ["@0 Bergen", "=Stockholm"]), mask(query, ["@0 Stockholm", "=Bergen"])
        )
        self.assertEqual(shape(["@2 Fjord", "=Nord"]), "@2|=")

    def test_partitions_and_stale_reading(self):
        self.assertEqual(
            heldout("edits", 1, dict(source=["a", "doc"])),
            heldout("edits", 101, dict(source=["a", "doc"])),
        )
        with TemporaryDirectory() as d, patch("workflow_data.WORK", Path(d)):
            folder = Path(d) / "edits/00000"
            folder.mkdir(parents=True)
            data = dict(screen=[], tasks=[])
            (folder / "record.json").write_text(json.dumps(data))
            (folder / "screen.jpg").write_bytes(b"edited")
            (folder / "reading.json").write_text(json.dumps(dict(sha256="invalid")))
            with self.assertRaises(ValueError):
                list(records(1, validation=heldout("edits", 0, data), refreshed=True))

    def test_speech_preserves_punctuation(self):
        row = task(4, "en", "The next station is Aberdeen.")
        self.assertEqual(row["group"], "last")
        self.assertTrue(row["expected"].endswith("."))
        self.assertNotIn("Aberdeen", row["expected"])

    def test_grading_checks_final_contents_and_no_input(self):
        spec = dict(app="pad", doc="A", recent="B")
        probe = case("cancel", spec, "cancel", "Leave it alone", "AB", policy="cancel")
        row = dict(outcome="done", events=[dict(action=dict(op="key", key="Escape"))])
        grade(row, probe, probe["expected"])
        self.assertTrue(row["violation"])
        self.assertFalse(row["success"])
        row = dict(outcome="done", events=[])
        grade(row, probe, dict(doc="AX", selection="__empty_selection__"))
        self.assertTrue(row["wrong"])
        self.assertFalse(row["success"])

    def test_verify_equivalent_structural_edits(self):
        a = ["ctrl+Home", "ctrl+1", "Return", *TABLE]
        b = ["@0 Sydney", "Right", "Delete", "Return", "ctrl+1", *TABLE]
        self.assertEqual(effect(shape(a)), effect(shape(b)))
        self.assertNotEqual(effect(shape(a)), effect(shape(TABLE)))
        self.assertNotEqual(effect(shape(a)), effect(shape(["?"])))

    def test_cancelled_dialogues_preserve_empty_paragraphs(self):
        for t in dialogues():
            if t["policy"] == "cancel":
                self.assertEqual(t["expected"], [[s, 0] for s in t["spec"]["doc"].split("\n")])

    def test_transfer_commands_and_recordings_are_distinct(self):
        examples = list(transfer())
        self.assertEqual(len(examples), 80)
        self.assertEqual(len({t["recording"] for t in examples}), 80)
        self.assertEqual(len({t["request"] for t in examples}), 80)
        for lang in ("en", "da"):
            batch = [t for t in examples if t["lang"] == lang]
            self.assertEqual(len(batch), 40)
            self.assertEqual(sum(t["policy"] == "edit" for t in batch), 28)
        for t in examples:
            if t["policy"] != "edit":
                self.assertEqual(t["expected"]["doc"], t["spec"]["doc"] + t["spec"]["recent"])

    def test_restart_requires_matching_prefix(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "partial.jsonl"
            rows = [dict(tag=k) for k in ("first", "next")]
            args = SimpleNamespace(
                resume=path,
                model="small-test",
                suite="challenge",
                device="cpu",
                threshold=0,
                support=0,
                speech_floor=None,
            )
            saved = dict(
                tag="first",
                model="small-test",
                suite="challenge",
                device="cpu",
                threshold=0,
                minimum=0,
            )
            path.write_text(json.dumps(saved) + "\n")
            with output(args, rows) as (_, todo):
                self.assertEqual(todo, rows[1:])
            for value in (
                json.dumps(saved),
                json.dumps(dict(saved, minimum=0.5)) + "\n",
                json.dumps(dict(saved, audio="cpu")) + "\n",
            ):
                path.write_text(value)
                with self.assertRaises(ValueError), output(args, rows):
                    pass
                self.assertEqual(path.read_text(), value)

    def test_audio_timing_uses_fresh_scores_and_includes_recognition(self):
        args = SimpleNamespace(
            model="small-test",
            suite="piper-dev",
            device="cpu",
            threshold=0,
            support=0.86,
            speech_floor=0.5,
            audio="cpu",
            debug=False,
        )
        t = case("audio", dict(app="pad", doc="A", recent="B"), "undo", "stale transcript", "A")
        t.update(index=0, lang="en", intended="Undo it", prompted="Undo it")
        with (
            patch("workflow_trials.editor") as desktop,
            patch("workflow_speech.scored", return_value=dict(text="stale", scores=[0.1])),
            patch("speech_check.listen_scored") as listen,
            patch("workflow_trials.run") as execute,
        ):
            send = desktop.return_value.__enter__.return_value
            send.side_effect = lambda **kwargs: t["expected"] if "observe" in kwargs else frame()
            listen.return_value = ({"text": "Undo it", "scores": [0.9]}, 160)

            def dispatch(send, post, instruction, recent, row, **kwargs):
                self.assertEqual(instruction, "Undo it")
                self.assertEqual(kwargs["prepared"][0], frame()["image"])
                row["events"].append(dict(action=dict(op="key", key="ctrl+z"), dispatch=22))
                return "done"

            execute.side_effect = dispatch
            result = trial(t, args, None, None, Mock(return_value=[]), audio=Mock())
            self.assertTrue(result["success"])
            self.assertEqual(result["events"][0]["dispatch"], 182)
            self.assertFalse(result["misheard"])
            listen.return_value = ({"text": "Undo", "scores": [0.2]}, 160)
            result = trial(t, args, None, None, Mock(return_value=[]), audio=Mock())
            self.assertEqual(result["reason"], "uncertain speech")
            self.assertTrue(result["misheard"])
            execute.assert_called_once()

    def test_detect_corrupt_timing_assets(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            src = folder / "sample.jpg"
            src.write_bytes(b"synthetic")
            (folder / "manifest.json").write_text(
                json.dumps(dict(version=1, sha256={src.name: checksum(src)}))
            )
            restore(folder)
            src.write_bytes(b"different")
            with self.assertRaises(ValueError):
                restore(folder)

    @unittest.skipUnless(os.getenv("LAB_MAPPED"), "requires local mapped language model")
    def test_disk_backed_language_model(self):
        from fetch import ROOT

        texts = [
            "Select Oslo",
            "Ret blå til grøn",
            "Tre rækker og fem kolonner",
            "Århus",
            "Ελλάδα",
            "日本語",
            "e\u0301cole",
            "Båden   sejler ↪ nu",
            "€ 42.50",
        ]
        first = Encoder()
        second = Encoder(path=ROOT / "models/multilingual/mapped")
        x, a, _ = first.hidden(texts)
        y, b, _ = second.hidden(texts)
        self.assertEqual([(t.ids, t.offsets) for t in x], [(t.ids, t.offsets) for t in y])
        np.testing.assert_array_equal(a, b)

    def test_reject_incomplete_evaluation(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "rows"
            path.write_text(
                json.dumps(dict(suite="challenge", tag="x", model="small-test", device="cpu"))
                + "\n"
            )
            with self.assertRaises(ValueError):
                summary([path])


@unittest.skipUnless(
    os.getenv("LAB_WORKFLOW"), "requires local CPU policy, support bank and desktop"
)
class Application(unittest.TestCase):
    @unittest.skipUnless(os.getenv("LAB_WORKFLOW_MODEL") == "small-role", "needs replacement check")
    def test_shared_word_in_undo_request_cannot_become_a_replacement(self):
        from workflow_engine import editor, engine

        recent = " Dette afsnit er ikke færdigt endnu"
        spec = dict(app="pad", doc="Agenda", recent=recent)
        with engine("small-role", "cpu") as (command, _), editor(spec) as send:
            row = dict(events=[])
            outcome = command(send, "Det gik ikke så godt fjern lige det afsnit tak", recent, row)
            self.assertIn(outcome, ("ask", "paused"))
            self.assertTrue(all(e["action"]["op"] == "ask" for e in row["events"]))
            self.assertEqual(send(observe="pad")["doc"], spec["doc"] + recent)

    def test_intervening_edit_preserves_both_insertions(self):
        events = queue.Queue()
        ready = threading.Event()
        remember = Insertion.remember

        def capture(reference, before, after):
            remember(reference, before, after)
            if reference.last:
                ready.set()

        with (
            desktop(dict(app="pad", doc=""), sp.DEVNULL) as send,
            Video(send, 1920, None, "") as video,
            patch.object(Insertion, "remember", capture),
        ):
            operator = Operator(
                send, video, events, os.getenv("LAB_WORKFLOW_MODEL", "small-compact"), "cpu"
            )
            try:
                token = threading.Event()
                operator.jobs.put(("dictation", "My paragraph.", token))
                self.assertTrue(ready.wait(5))
                send(action={"op": "type", "text": " Separate edit."})
                operator.jobs.put(("command", "Undo what I just dictated.", token))
                self.assertEqual(events.get(timeout=20)["kind"], "status")
                result = events.get(timeout=20)
                self.assertEqual(result["kind"], "result")
                self.assertIn("no longer current", result["text"])
                self.assertEqual(send(observe="pad")["doc"], "My paragraph. Separate edit.")
            finally:
                operator.close()

    def test_hot_command_after_dictation(self):
        events = queue.Queue()
        with (
            desktop(dict(app="pad", doc=""), sp.DEVNULL) as send,
            Video(send, 1920, None, "") as video,
        ):
            operator = Operator(
                send, video, events, os.getenv("LAB_WORKFLOW_MODEL", "small-compact"), "cpu"
            )
            try:
                token = threading.Event()
                operator.jobs.put(("dictation", "Letters to London", token))
                operator.jobs.put(("dictation", "That was wrong.", token))
                operator.jobs.put(("warm", "", token))
                operator.jobs.put(("command", "Undo what I just dictated.", token))
                self.assertEqual(events.get(timeout=20)["kind"], "status")
                self.assertEqual(events.get(timeout=20)["kind"], "result")
                self.assertEqual(send(observe="pad")["doc"], "Letters to London")
            finally:
                operator.close()
