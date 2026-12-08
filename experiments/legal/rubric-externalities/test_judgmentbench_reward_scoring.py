#!/usr/bin/env python3
"""Tests for JudgmentBench reward-model scoring metrics."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "reward_scoring", ROOT / "scripts" / "score_judgmentbench_reward_model.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class RewardScoringTest(unittest.TestCase):
    def test_padding_token_updates_composite_text_config(self) -> None:
        model = SimpleNamespace(
            config=SimpleNamespace(
                pad_token_id=None,
                text_config=SimpleNamespace(pad_token_id=None),
            )
        )
        MODULE.set_padding_token(model, 7)
        self.assertEqual(model.config.pad_token_id, 7)
        self.assertEqual(model.config.text_config.pad_token_id, 7)

    def test_reward_text_matches_trl_eos_handling(self) -> None:
        self.assertEqual(MODULE.reward_text("prompt", "answer", "<eos>"), "promptanswer<eos>")
        self.assertEqual(
            MODULE.reward_text("prompt", "answer<eos>", "<eos>"),
            "promptanswer<eos>",
        )

    def test_summary_uses_option_orientation_and_task_bootstrap(self) -> None:
        annotations = {
            "a1": {
                "annotation_id": "a1",
                "preferred_option": "A",
                "option_a_output_id": "o1",
                "option_b_output_id": "o2",
                "option_a_quality_level": "excellent",
                "option_a_quality_level_order": "3",
                "option_b_quality_level": "good",
                "option_b_quality_level_order": "2",
            },
            "a2": {
                "annotation_id": "a2",
                "preferred_option": "B",
                "option_a_output_id": "o3",
                "option_b_output_id": "o4",
                "option_a_quality_level": "intermediate",
                "option_a_quality_level_order": "1",
                "option_b_quality_level": "excellent",
                "option_b_quality_level_order": "3",
            },
        }
        scored = [
            {
                "annotation_id": "a1",
                "task_id": "t1",
                "chosen_output_id": "o1",
                "rejected_output_id": "o2",
                "chosen_reward": 1.0,
                "rejected_reward": 0.0,
                "chosen_words": 4,
                "rejected_words": 2,
            },
            {
                "annotation_id": "a2",
                "task_id": "t2",
                "chosen_output_id": "o4",
                "rejected_output_id": "o3",
                "chosen_reward": 0.0,
                "rejected_reward": 1.0,
                "chosen_words": 2,
                "rejected_words": 3,
            },
        ]
        result = MODULE.summarize_scores(scored, annotations)
        self.assertEqual(result["attorney_agreement"]["rate"], 0.5)
        self.assertEqual(result["chance_corrected_attorney_agreement"]["cohen_kappa"], 0.0)
        self.assertEqual(result["longer_output_selected"]["rate"], 1.0)
        self.assertEqual(result["exact_reward_ties"], 0)


if __name__ == "__main__":
    unittest.main()
