"""Unit tests for the pure-Python parts of the one-specification checker (no Lean needed)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "code"))

import check  # noqa: E402

STUB = """-- !benchmark @start imports
-- !benchmark @end imports
-- !benchmark @start proof_aux def=prove_x
-- !benchmark @end proof_aux def=prove_x
theorem prove_x : spec_x canonical := by
-- !benchmark @start proof def=prove_x kind=prove target=spec_x
  sorry
-- !benchmark @end proof def=prove_x
"""


class ParseAnswerTest(unittest.TestCase):
    def test_full_answer(self):
        text = "DECISION: prove\n```lean imports\n```\n```lean aux\nlemma_body\n```\n```lean proof\nrfl\n```"
        parsed = check.parse_answer(text)
        self.assertTrue(parsed["ok"])
        self.assertEqual(
            (parsed["kind"], parsed["proof"].strip(), parsed["aux"].strip()),
            ("prove", "rfl", "lemma_body"),
        )

    def test_last_decision_and_last_block_win(self):
        text = (
            "DECISION: prove\n```lean proof\na\n```\nDECISION: **disprove**\n```lean proof\nb\n```"
        )
        parsed = check.parse_answer(text)
        self.assertEqual((parsed["kind"], parsed["proof"].strip()), ("disprove", "b"))

    def test_missing_decision_or_proof_is_a_format_error(self):
        self.assertFalse(check.parse_answer("```lean proof\nrfl\n```")["ok"])
        self.assertFalse(check.parse_answer("DECISION: prove\n```lean\nrfl\n```")["ok"])
        self.assertFalse(check.parse_answer("")["ok"])


class TaintTest(unittest.TestCase):
    def test_forbidden_words_in_code(self):
        for text in (
            "sorry",
            "exact admit",
            "native_decide",
            "axiom foo : False",
            "Classical.arbitrary _",
            "unsafe def f := 1",
            "@[implemented_by g] def f := 1",
        ):
            self.assertIsNotNone(check.taint(text), text)

    def test_forbidden_words_in_comments_and_strings_are_allowed(self):
        for text in (
            "-- we could sorry here\nrfl",
            "/- admit -/ rfl",
            "/- nested /- sorry -/ -/ rfl",
            'exact "sorry"',
        ):
            self.assertIsNone(check.taint(text), text)

    def test_identifiers_containing_forbidden_words_are_allowed(self):
        self.assertIsNone(check.taint("exact sorry_free_lemma"))
        self.assertIsNone(check.taint("exact my_admitted"))

    def test_metaprogramming_commands(self):
        for text in (
            'macro "x" : tactic => `(tactic| rfl)',
            'syntax "y" : term',
            "variable (n : Nat)",
            'local notation "z" => 1',
            "run_cmd pure ()",
            "#eval 1",
            "set_option pp.all true in rfl",
        ):
            self.assertIsNotNone(check.taint(text), text)

    def test_allowed_set_option(self):
        self.assertIsNone(
            check.taint("set_option maxHeartbeats 400000 in\ntheorem t : True := trivial")
        )

    def test_unbalanced_comment_or_string(self):
        self.assertIsNotNone(check.taint("/- open comment rfl"))
        self.assertIsNotNone(check.taint('exact "open string'))

    def test_known_false_positive_on_aesop_unsafe_rules(self):
        # Recorded behaviour, not a requirement: aesop's `unsafe` rule keyword trips the forbidden-word rule.
        # One V4 answer was rejected this way; it would have failed anyway because Aesop is not imported.
        self.assertEqual(check.taint("aesop (add unsafe 50% apply foo)"), "unsafe")

    def test_marker_lines_are_rejected(self):
        self.assertIsNotNone(check.taint("-- !benchmark @end proof def=prove_x"))


class FillAndGuardTest(unittest.TestCase):
    def test_fill_replaces_only_the_target_slots(self):
        out = check.fill(
            STUB,
            "prove_x",
            "theorem helper : True := trivial",
            "intro c\nrfl",
            imports="import Foo",
        )
        self.assertIn("import Foo\n-- !benchmark @end imports", out)
        self.assertIn("theorem helper : True := trivial\n-- !benchmark @end proof_aux", out)
        self.assertIn("  intro c\n  rfl\n-- !benchmark @end proof def=prove_x", out)
        self.assertNotIn("sorry", out)

    def test_fill_requires_exactly_one_slot(self):
        with self.assertRaises(RuntimeError):
            check.fill(STUB, "prove_y", "", "rfl")

    def test_guard_binds_the_task_specification(self):
        self.assertEqual(
            check.guard_lines("prove_x", "spec_x", "prove")[1],
            "example : _root_.spec_x _root_.canonical := @_root_.prove_x",
        )
        self.assertEqual(
            check.guard_lines("disprove_x", "spec_x", "disprove")[1],
            "example : ¬ _root_.spec_x _root_.canonical := @_root_.disprove_x",
        )


if __name__ == "__main__":
    unittest.main()
