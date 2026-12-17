import unittest

from live_command import plan


class LiveCommandTest(unittest.TestCase):
    def edit(self, steps, request, line, recent=""):
        class Planner:
            def predict(self, *_):
                return steps

        return plan(Planner(), lambda *_: None, request, recent, line)

    def test_exact_unicode_range(self):
        line = "På vej til Oslo."
        edit = self.edit(["@0 Oslo", "=Berlin"], "Change Oslo to Berlin", line)
        self.assertEqual(edit, {"start": 11, "end": 15, "replacement": "Berlin"})

    def test_undo_only_verified_suffix(self):
        for recent in ("", "Other", "Oslo"):
            self.assertIsNone(self.edit(["ctrl+z"], "Undo", "Oslo!", recent))
        self.assertEqual(
            self.edit(["ctrl+z"], "Undo", "Note: Oslo! ", "Oslo! "),
            {"start": 6, "end": 12, "replacement": ""},
        )

    def test_no_arbitrary_actions_or_ambiguous_edits(self):
        for steps in (["ctrl+a"], ["ctrl+1"], ["@0 Oslo"], ["@0 Oslo", "=Rome"], ["?"]):
            self.assertIsNone(self.edit(steps, "Select Oslo", "Oslo and Oslo."))
        self.assertIsNone(
            self.edit(["@0 Oslo", "=Rome"], "Change Oslo to Berlin", "Oslo.")
        )
        self.assertIsNone(self.edit(["@0 Oslo"], "Select Oslo", "Oslo\nBerlin"))

    def test_verifier_can_veto(self):
        class Planner:
            def predict(self, *_):
                return ["@0 Oslo"]

        self.assertIsNone(
            plan(Planner(), lambda *_: "unclear", "Select Oslo", "", "Oslo.")
        )
