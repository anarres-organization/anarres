from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class NextMochiSftPanelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.panel = json.loads(
            (ROOT / "NEXT_MOCHI_SFT_PANEL_PROPOSAL.json").read_text(encoding="utf-8")
        )

    def test_panel_is_complete_factorial(self) -> None:
        candidates = self.panel["candidates"]
        coordinates = {
            (candidate["loop_filter"], candidate["wait_demonstrations"]) for candidate in candidates
        }
        self.assertEqual(coordinates, {(False, False), (False, True), (True, False), (True, True)})
        self.assertEqual(len({candidate["candidate_id"] for candidate in candidates}), 4)

    def test_panel_separates_non_environment_interventions(self) -> None:
        excluded = self.panel["excluded_from_this_panel"]
        self.assertIn("rollout-engine stall stopping", excluded)
        self.assertIn("RL antithrash penalties", excluded)
        self.assertIn("decoding repetition penalties", excluded)

    def test_panel_cannot_authorize_execution(self) -> None:
        self.assertEqual(self.panel["status"], "public_design_proposal_not_frozen")
        self.assertFalse(self.panel["execution_authorized"])
        self.assertIsNone(self.panel["starting_policy"]["checkpoint"])

    def test_panel_has_two_prediction_freezes(self) -> None:
        freezes = self.panel["prediction_freezes"]
        self.assertEqual(
            [freeze["stage"] for freeze in freezes],
            ["before Snowball training", "after Snowball scoring and before Mochi training"],
        )
        self.assertEqual(self.panel["validation_path"]["development"]["model"], "Snowball")
        self.assertEqual(self.panel["validation_path"]["prospective"]["model"], "Mochi")
        self.assertIn(
            "allocation regret against the best observed candidate and retaining the "
            "starting policy",
            self.panel["scoring"],
        )


if __name__ == "__main__":
    unittest.main()
