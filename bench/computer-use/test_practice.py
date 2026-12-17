"""Exercise scoring on saved screens only."""

import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from reading import Word
from workflow_cards import cases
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
