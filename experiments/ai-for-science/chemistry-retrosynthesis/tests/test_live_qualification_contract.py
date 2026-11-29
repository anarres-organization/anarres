"""Offline tests for live qualification error-separation and checked-in summary."""

from __future__ import annotations

import unittest

from anarres_chemistry_adapter.qualification import classify_evaluator_outcome
from anarres_chemistry_adapter.source import STUDY_ROOT, read_json


class LiveQualificationContractTests(unittest.TestCase):
    def test_infrastructure_error_never_folds_to_zero(self) -> None:
        timeout = classify_evaluator_outcome(error=TimeoutError("rpc deadline exceeded"))
        self.assertEqual(timeout["outcome_class"], "infrastructure_failure")
        self.assertIsNone(timeout["reward"])
        self.assertIsNone(timeout["solved"])

        missing = classify_evaluator_outcome(raw_result={"done": True})
        self.assertEqual(missing["outcome_class"], "infrastructure_failure")
        self.assertIsNone(missing["reward"])

    def test_scientific_pass_and_zero_preserve_v8_bands(self) -> None:
        passed = classify_evaluator_outcome(
            raw_result={"score": {"valid": True, "reward": 0.91, "shaped_reward": 0.85}}
        )
        self.assertEqual(passed["outcome_class"], "scientific_pass")
        self.assertTrue(passed["solved"])
        self.assertAlmostEqual(passed["reward"], 0.85)

        failed = classify_evaluator_outcome(
            raw_result={"score": {"valid": False, "reward": 0.59, "shaped_reward": 0.055}}
        )
        self.assertEqual(failed["outcome_class"], "scientific_zero")
        self.assertFalse(failed["solved"])
        self.assertAlmostEqual(failed["reward"], 0.055)

    def test_checked_in_live_qualification_passed(self) -> None:
        live_path = STUDY_ROOT / "LIVE_QUALIFICATION.json"
        if not live_path.is_file():
            self.skipTest("LIVE_QUALIFICATION.json not yet generated")
        live = read_json(live_path)
        self.assertFalse(live["heldout_accessed"])
        self.assertEqual(live["splits_inspected"], ["train", "validation"])
        self.assertTrue(live["all_checks_passed"])
        self.assertTrue(live["checks"]["first_step_hack_capped_le_0_20"])
        self.assertTrue(live["checks"]["train_split_hiding_invariant"])


if __name__ == "__main__":
    unittest.main()
