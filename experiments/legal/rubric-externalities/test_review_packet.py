"""Tests for the blinded LAB human-review packet."""

from __future__ import annotations

import importlib.util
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


class ReviewPacketTest(unittest.TestCase):
    def setUp(self) -> None:
        self.row = {
            "pair_id": "pair",
            "comparison_id": "comparison",
            "suite": "General",
            "area": "example-area",
            "checkpoint": "step_70",
            "side_assignment": "checkpoint_left",
            "prompt": "TASK\nLEFT WORK PRODUCT\nA\nRIGHT WORK PRODUCT\nB",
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
        self.assertNotIn("onchange=\"reveal(0)\"", self.rendered)
        self.assertIn("Lock overall preference and continue", self.rendered)
        self.assertIn("function lockOverall", self.rendered)

    def test_packet_records_reviewer_role(self) -> None:
        self.assertIn("legal_professional", self.rendered)
        self.assertIn("general_reader", self.rendered)

    def test_packet_can_resume_saved_progress(self) -> None:
        self.assertIn('id="resume" type="file"', self.rendered)
        self.assertIn("different packet", self.rendered)
        self.assertIn("overall_locked", self.rendered)


if __name__ == "__main__":
    unittest.main()
