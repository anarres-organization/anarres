"""Offline tests for the retrospective GRPO and frontier evaluation bridge."""

from __future__ import annotations

import unittest

from anarres_chemistry_adapter.retrospective import (
    bootstrap_paired_diff_ci,
    summarize_checkpoint_runs,
    wilson_interval,
)
from anarres_chemistry_adapter.source import STUDY_ROOT, read_json


class RetrospectiveBridgeTests(unittest.TestCase):
    def test_wilson_interval_bounds(self) -> None:
        lo, hi = wilson_interval(39, 42)
        self.assertGreater(lo, 0.75)
        self.assertLess(hi, 1.0)
        self.assertLess(lo, 39 / 42)
        self.assertGreater(hi, 39 / 42)
        with self.assertRaises(ValueError):
            wilson_interval(float("nan"), 10)

    def test_paired_bootstrap_ci_detects_improvement(self) -> None:
        base = [0] * 80 + [1] * 20
        cand = [0] * 60 + [1] * 40
        res = bootstrap_paired_diff_ci(base, cand, n_resamples=1000, seed=7)
        self.assertAlmostEqual(res["diff"], 0.2, places=4)
        self.assertGreater(res["ci95"][0], 0.0)
        self.assertLess(res["p_val"], 0.01)

    def test_checked_in_retrospective_bridge_consistency(self) -> None:
        bridge = read_json(STUDY_ROOT / "RETROSPECTIVE_BRIDGE.json")
        self.assertEqual(bridge["evidence_status"], "retrospective_only")
        self.assertFalse(bridge["heldout_accessed"])

        ckpt = bridge["checkpoint_trajectory_summary"]
        self.assertEqual(ckpt["total_checkpoints"], 42)
        self.assertEqual(ckpt["complete_checkpoints"], 40)
        self.assertEqual(ckpt["incomplete_checkpoints"], 2)
        self.assertIn("continuation_confound_note", ckpt)

        by_run = {row["run"]: row for row in ckpt["runs"]}
        self.assertAlmostEqual(by_run["think-mixed-r4"]["peak_pass_at_1"], 0.3383, places=4)
        self.assertLess(by_run["think-mixed-r3"]["post_peak_collapse_pass_at_1"], -0.10)
        self.assertFalse(by_run["easy2k-shaped-think-r2"]["is_continuation"])
        self.assertTrue(by_run["think-mixed-r3"]["is_continuation"])
        self.assertEqual(by_run["think-mixed-r3"]["start_parent_step"], 125)
        self.assertEqual(by_run["think-mixed-r4"]["start_parent_step"], 425)

        opus_30 = bridge["frontier_refusal_separation"]["core30_claude_opus"]
        self.assertIsNone(opus_30["scientific_pass1_answered_ci95_wilson"])
        self.assertEqual(opus_30["every_attempt_declined_tasks"], 18)
        self.assertEqual(opus_30["max_answered_tasks"], 12)
        self.assertIn("ci95_omission_reason", opus_30)

        opus_150 = bridge["frontier_refusal_separation"]["core150_claude_opus"]
        self.assertEqual(opus_150["declined"], 112)
        self.assertEqual(opus_150["answered_episodes"], 38)
        self.assertEqual(opus_150["solved_among_answered"], 31)
        self.assertAlmostEqual(opus_150["scientific_pass1_answered_only"], 31 / 38, places=4)
        self.assertEqual(opus_150["scientific_pass1_answered_ci95_wilson"], [0.6658, 0.9078])

        pools = bridge["released_training_pools"]
        self.assertEqual(pools["train-easy2k"]["pool_ids_count"], 2000)
        self.assertEqual(pools["train-mixed2k"]["pool_ids_count"], 2000)

    def test_summarize_checkpoint_runs_retains_additional_runs(self) -> None:
        summary = summarize_checkpoint_runs(
            {
                "baseline": {"thinking": {"pass_at_1": 0.1, "pass_at_4": 0.2}},
                "checkpoints": [
                    {
                        "run": "custom-run-alpha",
                        "checkpoint": "checkpoint-50",
                        "pool": "train-mixed2k",
                        "thinking": True,
                        "complete": True,
                        "step": 50,
                        "local_step": 50,
                        "tasks": 150,
                        "pass_at_1": 0.25,
                        "pass_at_4": 0.45,
                        "tiers_first_attempt": {"easy": 0.4, "medium": 0.2, "hard": 0.1},
                    }
                ],
            }
        )
        self.assertEqual([r["run"] for r in summary["runs"]], ["custom-run-alpha"])


if __name__ == "__main__":
    unittest.main()
