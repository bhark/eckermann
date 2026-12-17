"""Tests for general desktop commands, independent of any particular application."""

import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

from cross_app import CROSS
from lab import play
from reading import Word, url
from screen_control import Controller, changes, comparison, landmarks
from video import thumbnail


def frame(color):
    data = url(Image.new("RGB", (800, 450), color)).split(",", 1)[1]
    return {"image": data, "cursor": [10, 10]}


def proposal(action, goal="visible change"):
    return {
        "choices": [
            {"message": {"content": json.dumps({"goal": goal, "action": action})}}
        ]
    }


class ObservationTests(unittest.TestCase):
    def test_landmarks_use_mouse_grid_and_preserve_lines(self):
        image = Image.new("RGB", (1000, 500))
        reader = Mock(
            return_value=[
                Word("Lørdag", (10, 40, 90, 60), 98, (1,)),
                Word("?", (30, 40, 50, 60), 2, (1,)),
                Word("6", (90, 40, 110, 60), 98, (1,)),
                Word("OK", (390, 290, 410, 310), 98, (2,)),
            ]
        )
        self.assertEqual(
            landmarks(image, reader), ["Lørdag(50,100) 6(100,100)", "OK(400,600)"]
        )

    def test_close_up_aligned_at_screen_edges(self):
        before = Image.new("RGB", (900, 600), "white")
        after = before.copy()
        after.putpixel((899, 599), (255, 0, 0))
        for action, changed in [
            ({"x": 1000, "y": 1000}, None),
            ({"key": "x"}, [982, 984, 1000, 1000]),
        ]:
            pair = comparison(before, after, action, changed)
            self.assertEqual(pair.getpixel((447, 127)), (255, 255, 255))
            self.assertEqual(pair.getpixel((447, 259)), (255, 0, 0))
        self.assertIsNone(comparison(before, after, {}, None))
        self.assertIsNone(
            comparison(before, after.resize((600, 400)), {"x": 0, "y": 0}, None)
        )

    def test_no_fixture_data_or_unvalidated_input(self):
        state = {
            "instruction": "Flyt denne",
            "last_dictation": "coast",
            "actions": [],
            "app": "private",
            "expected": "secret",
            "case": "hidden",
        }
        post = Mock(return_value=proposal({"op": "key", "key": "ctrl+alt+t"}))
        controller = Controller(post, lambda *_: [])
        with self.assertRaises(ValueError):
            controller.propose(state, frame("white"))
        request = json.loads(
            post.call_args.args[1]["messages"][1]["content"][-1]["text"]
        )
        self.assertEqual(
            request,
            {
                "request": "Flyt denne",
                "last_dictation": "coast",
                "previous_inputs": [],
                "ocr": [],
            },
        )
        self.assertIsNone(controller.goal)
        self.assertIsNone(controller.previous)

    def test_stale_predictions_never_enter_goal_or_action_history(self):
        post = Mock(
            side_effect=[
                proposal({"op": "key", "key": "BackSpace"}, "stale"),
                proposal({"op": "click", "x": 500, "y": 500}, "fresh"),
                proposal({"op": "done"}),
            ]
        )
        video = Mock()
        frames = [
            frame(c) for c in ("black", "white", "white", "white", "blue", "blue")
        ]
        video.grab.side_effect = [(f, thumbnail(f)) for f in frames]
        args = SimpleNamespace(
            mode="observe", frames=1, width=1920, interactive=False, detail=False
        )
        send = Mock()
        row = {"events": []}
        result = play(
            send, args, post, lambda *_: [], "do it", "", None, row, video=video
        )
        self.assertEqual(result, "done")
        send.assert_called_once_with(action={"op": "click", "x": 960, "y": 540})
        self.assertTrue(row["events"][0]["stale"])
        last = post.call_args.args[1]["messages"][1]["content"]
        self.assertEqual(
            [item["type"] for item in last], ["image_url", "image_url", "text"]
        )
        request = json.loads(last[-1]["text"])
        self.assertEqual(request["goal"], "fresh")
        self.assertEqual(
            request["previous_inputs"], [{"op": "click", "x": 500, "y": 500}]
        )

    def test_detect_single_character_at_native_resolution(self):
        before = Image.new("RGB", (1920, 1080), "white")
        after = before.copy()
        after.paste("black", (960, 540, 966, 552))
        self.assertIsNone(changes(before, before))
        self.assertEqual(changes(before, after), [500, 500, 503, 511])

    def deliberate(self, replies, cancelled=None):
        video = Mock()
        image = frame("white")
        video.grab.return_value = (image, thumbnail(image))
        args = SimpleNamespace(
            mode="deliberate", frames=1, width=1920, interactive=False, detail=False
        )
        row = {"events": []}
        post = Mock(side_effect=replies)
        send = Mock()
        result = play(
            send,
            args,
            post,
            lambda *_: [],
            "request",
            "recent",
            None,
            row,
            video=video,
            cancelled=cancelled,
        )
        send.assert_not_called()
        return result, row, post

    def test_separate_check_does_not_see_the_proposed_answer(self):
        claim = proposal({"op": "done"}, "private goal")
        rejected = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"result": "incomplete", "difference": "still missing"}
                        )
                    }
                }
            ]
        }
        result, row, post = self.deliberate([claim, rejected, claim, rejected])
        self.assertEqual(result, "paused")
        self.assertEqual(
            [e["completion_check"] for e in row["events"]], ["incomplete", "incomplete"]
        )
        self.assertTrue(all(e["blocked"] for e in row["events"]))

        def request(index):
            parts = post.call_args_list[index].args[1]["messages"][1]["content"]
            return json.loads(parts[-1]["text"])

        self.assertEqual(
            request(1),
            {
                "request": "request",
                "last_dictation": "recent",
                "before": [],
                "after": [],
            },
        )
        self.assertEqual(request(2)["missing_effect"], "still missing")
        self.assertEqual(post.call_count, 4)

    def test_uncertain_check_does_not_retry(self):
        check = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"result": "uncertain", "difference": "obscured"}
                        )
                    }
                }
            ]
        }
        result, _, post = self.deliberate([proposal({"op": "done"}), check])
        self.assertEqual(result, "paused")
        self.assertEqual(post.call_count, 2)

    def test_interruption_during_review_wins_over_completion(self):
        cancelled = threading.Event()

        def responses(*args):
            if args[1]["response_format"]["json_schema"]["name"] == "step":
                return proposal({"op": "done"})
            cancelled.set()
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"result": "complete", "difference": "changed"}
                            )
                        }
                    }
                ]
            }

        result, _, _ = self.deliberate(responses, cancelled)
        self.assertEqual(result, "interrupted")

    def test_all_cross_app_requests_require_a_change(self):
        self.assertEqual(len(CROSS), 12)
        self.assertEqual(len({case.spec["app"] for case in CROSS.values()}), 5)
        for case in CROSS.values():
            self.assertFalse(case.ask)
            for outcome in ("ask", "paused", "loop", "error", "timeout"):
                self.assertFalse(case.score(case.expected, outcome))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "case": key,
                "lang": language,
                "model": "omni",
                "mode": "observe",
                "width": 1920,
                "frames": 1,
                "video": True,
                "detail": False,
                "device": "cpu",
                "custom": False,
                "instruction": getattr(case, language),
                "outcome": "loop",
                "success": False,
                "events": [],
                "final": case.expected,
            }
            for key, case in CROSS.items()
            for language in ("da", "en")
        ]

    def test_require_complete_comparable_runs(self):
        from cross_review import audit

        self.assertEqual(len(audit(self.rows)), 24)
        with self.assertRaises(ValueError):
            audit(self.rows[:-1])
        with self.assertRaises(ValueError):
            audit([*self.rows, self.rows[0]])
        with self.assertRaises(ValueError):
            audit([*self.rows[:-1], {**self.rows[-1], "model": "other"}])

    def test_refuse_to_report_a_claim_as_success(self):
        from cross_review import audit

        self.rows[0].update(success=True)
        with self.assertRaises(ValueError):
            audit(self.rows)
        self.rows[0].update(outcome="done", final=None)
        with self.assertRaises(ValueError):
            audit(self.rows)
        self.rows[0].update(success=False, custom=True)
        with self.assertRaises(ValueError):
            audit(self.rows)
