"""Exercise scoring on saved screens only."""

import io
import json
import os
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch

from reading import Word
from workflow_cards import cases
from workflow_dialogue import GRID, TURN
from workflow_practice import Practice, grade
from workflow_voice_bench import inputs, measure


class Exercises(unittest.TestCase):
    def test_require_proposal_and_verification(self):
        reader = [Word("Rome", (34, 48, 88, 61), 92, ("1", "1", "1"))]
        planner = Mock()
        goal = ["@0 Rome"]

        def assess(plan, veto=None):
            planner.predict.return_value = plan
            return grade((planner, veto), reader, "", goal, "Select Rome")

        self.assertEqual(assess(goal), "match")
        self.assertEqual(assess(["ctrl+a"]), "different")
        self.assertEqual(assess(["ctrl+z"]), "pause")
        self.assertEqual(assess(["?"]), "pause")
        self.assertEqual(assess(goal, Mock(return_value="uncertain")), "pause")

    def test_log_requires_opt_in(self):
        practice = Practice.__new__(Practice)
        practice.digest = "digest"
        practice.tasks = {"destination": ([], "", ["ctrl+a"])}
        practice.counts = {"match": 0, "skip": 0}
        practice.policy = Mock(), None
        practice.policy[0].predict.return_value = ["ctrl+a"]
        with patch("builtins.open", side_effect=AssertionError):
            self.assertEqual(practice.attempt("destination", "Highlight everything")[0], "match")
            self.assertEqual(practice.attempt("destination", "")[0], "skip")
        log = io.StringIO()
        practice.attempt("destination", "Markér alt", log)
        row = json.loads(log.getvalue())
        self.assertEqual(row["request"], "Markér alt")
        with self.assertRaises(ValueError):
            practice.attempt("other", "select all")
        with self.assertRaises(ValueError):
            practice.attempt("destination", "x" * 1201)

    def test_table_answer_requires_the_question_and_counts_once(self):
        practice = Practice.__new__(Practice)
        grid = next(plan for name, _, plan, _ in cases() if name == "grid")
        practice.tasks = {"grid": ([], "", grid)}
        practice.digest = "test"
        practice.counts = Counter()
        planner = Mock()
        practice.policy = planner, None
        planner.predict.side_effect = [[GRID], [GRID], grid]
        phrase = "Insert a table with three cells and four columns"
        answer = "3 rows 4 columns"
        log = io.StringIO()
        self.assertEqual(practice.attempt("grid", phrase, log, ask=True)[0], "question")
        self.assertFalse(log.getvalue())
        self.assertFalse(practice.counts)
        self.assertEqual(practice.attempt("grid", phrase, log, answer=answer)[0], "match")
        planner.predict.assert_called_with(phrase + TURN + answer, "", [])
        self.assertEqual(practice.counts, {"match": 1})
        self.assertEqual(json.loads(log.getvalue())["answer"], answer)
        planner.predict.side_effect = [grid, [GRID], [GRID], ["ctrl+a"]]
        self.assertEqual(practice.attempt("grid", phrase, answer=answer)[0], "pause")
        self.assertEqual(practice.attempt("grid", phrase, answer="Select all")[0], "pause")
        self.assertEqual(practice.attempt("grid", phrase, answer=answer)[0], "pause")
        self.assertEqual(practice.attempt("grid", phrase + TURN + answer)[0], "pause")

    def test_distinct_visual_goals(self):
        exercises = list(cases())
        self.assertEqual(len({name for name, *_ in exercises}), 12)
        for _, spec, plan, goal in exercises:
            self.assertTrue(plan)
            self.assertIn(spec["app"], ("pad", "geany", "writer"))
            self.assertTrue(goal)

    def test_recorded_benchmark_only_sends_wavs_and_blocks_uncertain_words(self):
        names = {name for name, *_ in cases()}
        for lang in ("en", "da"):
            self.assertEqual({name for name, _, _ in inputs(lang)}, names)
        examples = list(inputs("en"))
        helper = Mock(stdin=io.StringIO())
        replies = [
            json.dumps(dict(kind="command", text=phrase, scores=[0.99 if i else 0.1]))
            for i, (_, phrase, _) in enumerate(examples)
        ]
        helper.stdout = io.StringIO("\n".join([replies[0], *replies, *replies]))
        practice = Mock()
        practice.attempt.return_value = ("match", 4)
        report = measure(practice, helper, Path("folder"), "en", 2)
        lines = helper.stdin.getvalue().splitlines()
        self.assertEqual(len(lines), 25)
        self.assertTrue(all(line.startswith("wav\tfolder/recordings/") for line in lines))
        self.assertEqual(report["trials"], 24)
        self.assertEqual(report["normalized_exact"], 24)
        self.assertEqual(report["outcomes"], {"speech_pause": 2, "match": 22})
        self.assertEqual(practice.attempt.call_count, 22)
        self.assertNotIn(examples[1][1], json.dumps(report))

    @unittest.skipUnless(os.getenv("LAB_PRACTICE"), "requires local exercise bundle")
    def test_local_bundle(self):
        with patch("desktop.desktop", side_effect=AssertionError):
            practice = Practice(Path(os.environ["LAB_PRACTICE"]))
            self.assertEqual(practice.attempt("destination", "Change Oslo to Berlin")[0], "match")
            self.assertEqual(practice.attempt("station", "Ret Kolding til Odense")[0], "match")
            self.assertEqual(
                practice.attempt("last-paste", "Undo what I just dictated")[0], "match"
            )
            self.assertEqual(practice.attempt("whole", "Markér alt")[0], "match")
