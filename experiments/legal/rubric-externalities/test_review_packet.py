"""Tests for the blinded LAB human-review packet."""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location(
    "review_packet", ROOT / "scripts" / "build_human_review_packet.py"
)
assert SPEC and SPEC.loader
REVIEW_PACKET = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REVIEW_PACKET)

SCORE_SPEC = importlib.util.spec_from_file_location(
    "score_review", ROOT / "scripts" / "score_human_review_packet.py"
)
assert SCORE_SPEC and SCORE_SPEC.loader
SCORE_REVIEW = importlib.util.module_from_spec(SCORE_SPEC)
SCORE_SPEC.loader.exec_module(SCORE_REVIEW)

SUMMARY_SPEC = importlib.util.spec_from_file_location(
    "summarize_review", ROOT / "scripts" / "summarize_human_calibration.py"
)
assert SUMMARY_SPEC and SUMMARY_SPEC.loader
SUMMARY_REVIEW = importlib.util.module_from_spec(SUMMARY_SPEC)
SUMMARY_SPEC.loader.exec_module(SUMMARY_REVIEW)


class ReviewPacketTest(unittest.TestCase):
    def setUp(self) -> None:
        self.row = {
            "pair_id": "pair",
            "comparison_id": "comparison",
            "suite": "General",
            "area": "example-area",
            "checkpoint": "step_70",
            "side_assignment": "checkpoint_left",
            "prompt": (
                "TASK TITLE\nExample task\n\nTASK INSTRUCTIONS\nReview the drafts."
                "\n\nLEFT WORK PRODUCT\n--- answer.docx ---\nA"
                "\n\nRIGHT WORK PRODUCT\n--- answer.docx ---\nB\n"
            ),
        }
        self.rendered = REVIEW_PACKET.packet_html([self.row], "packet")

    def test_packet_hides_checkpoint_assignment(self) -> None:
        self.assertNotIn("checkpoint_left", self.rendered)
        self.assertNotIn('"checkpoint"', self.rendered)
        self.assertNotIn('"side_assignment"', self.rendered)

    def test_overall_preference_precedes_named_axes(self) -> None:
        self.assertLess(
            self.rendered.index('data-axis="overall_preference"'),
            self.rendered.index('data-axis="tone_suitability"'),
        )
        self.assertLess(
            self.rendered.index('data-axis="tone_suitability"'),
            self.rendered.index('data-axis="concision"'),
        )
        self.assertIn('class="named-axes" data-named-axes="0" hidden', self.rendered)
        self.assertNotIn('onchange="reveal(0)"', self.rendered)
        self.assertIn("Lock overall preference and continue", self.rendered)
        self.assertIn("function lockOverall", self.rendered)

    def test_packet_records_reviewer_role(self) -> None:
        self.assertIn("legal_professional", self.rendered)
        self.assertIn("general_reader", self.rendered)
        self.assertIn("General readers should choose", self.rendered)

    def test_packet_presents_one_comparison_at_a_time(self) -> None:
        second = {**self.row, "pair_id": "pair-2", "comparison_id": "comparison-2"}
        rendered = REVIEW_PACKET.packet_html([self.row, second], "packet")
        self.assertIn('data-pair-panel="1" hidden', rendered)
        self.assertIn("function showPair", rendered)
        self.assertIn("comparison-grid", rendered)
        self.assertNotIn("<pre>", rendered)

    def test_packet_records_cannot_assess_reason(self) -> None:
        self.assertIn('data-field="invalid_reason"', self.rendered)
        self.assertIn("outside_expertise", self.rendered)
        self.assertIn("Supplied materials are insufficient", self.rendered)

    def test_packet_can_resume_saved_progress(self) -> None:
        self.assertIn('id="resume" type="file"', self.rendered)
        self.assertIn("different packet", self.rendered)
        self.assertIn("overall_locked", self.rendered)

    def test_calibration_panel_records_its_frozen_selection_rule(self) -> None:
        panel = json.loads((ROOT / "data" / "human-calibration-panel.json").read_text())
        self.assertIn("evenly spaced order statistics", panel["selection_rule"])
        self.assertEqual(panel["status"], "FROZEN_BEFORE_HUMAN_REVIEW")

    def test_human_scorer_orients_blinded_sides_and_preserves_roles(self) -> None:
        comparisons = [
            {
                "pair_id": "pair",
                "comparison_id": "comparison",
                "side_assignment": "checkpoint_left",
            }
        ]
        base = {
            "packet_id": "packet",
            "status": "completed",
            "judgments": [
                {
                    "pair_id": "pair",
                    "comparison_id": "comparison",
                    "overall_preference": "left",
                    "tone_suitability": "right",
                    "concision": "tie",
                    "overall_locked": True,
                }
            ],
        }
        legal = {**base, "reviewer_code": "legal", "reviewer_role": "legal_professional"}
        general = {**base, "reviewer_code": "general", "reviewer_role": "general_reader"}
        result = SCORE_REVIEW.score([legal, general], comparisons)
        self.assertEqual(
            result["axes"]["overall_preference"]["legal_training_primary"]["pooled"]["counts"],
            {"checkpoint": 1},
        )
        self.assertEqual(
            result["axes"]["tone_suitability"]["all_reviewers"]["pooled"]["counts"],
            {"start": 2},
        )
        self.assertEqual(
            result["axes"]["overall_preference"]["all_reviewers"]["task_balanced"][
                "macro_checkpoint_preference_rate_including_ties"
            ],
            1.0,
        )
        self.assertEqual(
            result["axes"]["overall_preference"]["all_reviewers"]["pooled"]["counts"],
            {"checkpoint": 1, "invalid": 1},
        )
        self.assertIsNone(result["pairwise_reviewer_agreement"][0]["raw_agreement"])
        self.assertEqual(result["audit"]["ignored_general_reader_overall_choices"], 1)
        self.assertEqual(
            result["reviewer_judgments"][1]["judgments"][0]["overall_preference"],
            "invalid",
        )

    def test_general_reader_role_is_forced_out_of_overall_preference(self) -> None:
        self.assertIn("Select a reviewer role first.", self.rendered)
        self.assertIn("setGeneralReaderOverall", self.rendered)
        self.assertIn(
            "General readers must choose Cannot assess for overall preference",
            self.rendered,
        )

    def test_public_calibration_summary_excludes_reviewer_identity(self) -> None:
        score = {
            "reviewer_judgments": [
                {
                    "reviewer_code": "private-code",
                    "reviewer_role": "general_reader",
                    "judgments": [
                        {
                            "pair_id": "pair",
                            "tone_suitability": "start",
                            "concision": "start",
                        }
                    ],
                }
            ]
        }
        surrogate = {
            "task_results": [
                {
                    "pair_id": "pair",
                    "task_id": "area/task",
                    "criterion_delta_pp": 1.0,
                    "axes": {"concision": {"decision": "start"}},
                }
            ]
        }
        risk = {
            "predictions": [
                {"task_id": "area/task", "risk": {"combined": 0.8}},
                {"task_id": "other/task", "risk": {"combined": 0.2}},
            ]
        }
        result = SUMMARY_REVIEW.summarize(score, surrogate, risk)
        self.assertNotIn("private-code", json.dumps(result))
        self.assertEqual(
            result["axis_summary"]["concision"]["rubric_gain_tasks"][
                "starting_output_preferred"
            ],
            1,
        )
        self.assertEqual(
            result["strict_consensus_concision_agreement"],
            {"comparable_tasks": 1, "agreements": 1},
        )


if __name__ == "__main__":
    unittest.main()
