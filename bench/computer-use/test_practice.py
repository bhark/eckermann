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
