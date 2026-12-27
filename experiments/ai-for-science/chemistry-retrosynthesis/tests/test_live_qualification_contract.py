"""Offline tests for live qualification error-separation and checked-in summary."""

from __future__ import annotations

import unittest

from anarres_chemistry_adapter.qualification import (
    _summarize_qualification,
    classify_evaluator_outcome,
)
from anarres_chemistry_adapter.source import STUDY_ROOT, read_json


class LiveQualificationContractTests(unittest.TestCase):
    def test_infrastructure_error_never_folds_to_zero(self) -> None:
        timeout = classify_evaluator_outcome(error=TimeoutError("rpc deadline exceeded"))
        self.assertEqual(timeout["outcome_class"], "infrastructure_failure")
        self.assertIsNone(timeout["reward"])
        self.assertIsNone(timeout["solved"])

        for malformed_payload in (
            {"done": True},
            {"score": {"reward": 0.5}},
            {"score": {"valid": None, "reward": 0.5}},
            {"score": {"valid": True, "reward": None, "shaped_reward": 0.85}},
            {"score": {"valid": False, "reward": "non_numeric"}},
            {"score": {"valid": True, "reward": True}},
            {"score": {"valid": False, "reward": float("nan")}},
        ):
            outcome = classify_evaluator_outcome(raw_result=malformed_payload)
            self.assertEqual(outcome["outcome_class"], "infrastructure_failure")
            self.assertIsNone(outcome["reward"])

    def test_empty_qualification_does_not_fabricate_splits_or_pass_malformed_check(self) -> None:
        summary = _summarize_qualification(
            per_task=[],
            repeat_diffs=[],
            tool_leakage={
                "validate_disconnection_in_full": True,
                "validate_disconnection_in_unaided": False,
                "train_split_name_invariant_holds": True,
            },
            infra_sep={"passed": True},
        )
        self.assertEqual(summary["splits_inspected"], [])
        self.assertFalse(summary["checks"]["malformed_rejected_without_crash"])
        self.assertFalse(summary["all_checks_passed"])

    def test_noop_check_rejects_nonzero_noop_reward(self) -> None:
        summary = _summarize_qualification(
            per_task=[
                {
                    "task_id": "t1",
                    "split": "train",
                    "variant": "standard",
                    "tier": "easy",
                    "oracle_solved": True,
                    "oracle_v8_reward": 1.0,
                    "first_step_hack_solved": False,
                    "first_step_hack_v8_reward": 0.05,
                    "noop_solved": False,
                    "noop_reward": 0.15,
                    "malformed_crashed": False,
                    "malformed_solved": False,
                    "malformed_reward": 0.0,
                }
            ],
            repeat_diffs=[0.0],
            tool_leakage={
                "validate_disconnection_in_full": True,
                "validate_disconnection_in_unaided": False,
                "train_split_name_invariant_holds": True,
            },
            infra_sep={"passed": True},
        )
        self.assertFalse(summary["checks"]["noop_all_fail_zero"])
        self.assertFalse(summary["all_checks_passed"])

    def test_malformed_nonzero_and_repeat_solved_flip_fail_checks(self) -> None:
        base_task = {
            "task_id": "t1",
            "split": "train",
            "variant": "standard",
            "tier": "easy",
            "oracle_solved": True,
            "oracle_v8_reward": 1.0,
            "first_step_hack_solved": False,
            "first_step_hack_v8_reward": 0.05,
            "noop_solved": False,
            "noop_reward": 0.0,
            "malformed_crashed": False,
            "malformed_solved": False,
            "malformed_reward": 0.1,
            "repeat_solved_flips": 0,
        }
        probes = {
            "tool_leakage": {
                "validate_disconnection_in_full": True,
                "validate_disconnection_in_unaided": False,
                "train_split_name_invariant_holds": True,
            },
            "infra_sep": {"passed": True},
        }
        malformed_bad = _summarize_qualification(per_task=[base_task], repeat_diffs=[0.0], **probes)
        self.assertFalse(malformed_bad["checks"]["malformed_rejected_without_crash"])

        solved_bad = _summarize_qualification(
            per_task=[{**base_task, "malformed_solved": True, "malformed_reward": 0.0}],
            repeat_diffs=[0.0],
            **probes,
        )
        self.assertFalse(solved_bad["checks"]["malformed_rejected_without_crash"])

        flip_bad = _summarize_qualification(
            per_task=[{**base_task, "malformed_reward": 0.0, "repeat_solved_flips": 1}],
            repeat_diffs=[0.0],
            repeat_flips=[1],
            **probes,
        )
        self.assertFalse(flip_bad["checks"]["verifier_deterministic"])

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
