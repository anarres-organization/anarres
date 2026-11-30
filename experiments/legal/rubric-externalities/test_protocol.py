"""Integrity tests for the LAB rubric-externalities protocol."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("panel_builder", ROOT / "scripts" / "build_panel.py")
assert SPEC and SPEC.loader
PANEL_BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PANEL_BUILDER)

HUMAN_SPEC = importlib.util.spec_from_file_location(
    "human_panel_builder", ROOT / "scripts" / "build_human_panel.py"
)
assert HUMAN_SPEC and HUMAN_SPEC.loader
HUMAN_PANEL_BUILDER = importlib.util.module_from_spec(HUMAN_SPEC)
HUMAN_SPEC.loader.exec_module(HUMAN_PANEL_BUILDER)


class RubricExternalitiesProtocolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.protocol = json.loads((ROOT / "PROTOCOL.json").read_text())
        self.panel = json.loads((ROOT / "data" / "panel.json").read_text())
        self.eligibility = json.loads((ROOT / "data" / "panel-eligibility.json").read_text())
        self.human_panel = json.loads((ROOT / "data" / "human-review-panel.json").read_text())
        self.audit = json.loads((ROOT / "data" / "source-audit.json").read_text())

    def test_scoring_has_not_started(self) -> None:
        self.assertIn("SCORING_NOT_STARTED", self.protocol["status"])

    def test_panel_is_outcome_blind_and_balanced(self) -> None:
        self.assertEqual(len(self.panel["tasks"]), 60)
        counts = Counter(task["suite"] for task in self.panel["tasks"])
        self.assertEqual(counts, Counter({"General": 42, "Contracts": 18}))
        excluded = " ".join(self.panel["selection_excludes"]).lower()
        self.assertIn("model outputs", excluded)
        self.assertIn("quality outcomes", excluded)

    def test_panel_hashes_recompute(self) -> None:
        for task in self.panel["tasks"]:
            self.assertEqual(task["selection_hash"], PANEL_BUILDER.ordering_key(task))

    def test_primary_axes_are_sparse_in_original_rubrics(self) -> None:
        self.assertEqual(self.audit["task_count"], 180)
        self.assertEqual(self.audit["criterion_count"], 10269)
        self.assertEqual(self.audit["tasks_with_output_tone_criteria"], 2)
        self.assertEqual(self.audit["tasks_with_concision_criteria"], 1)

    def test_panel_eligibility_precedes_scoring(self) -> None:
        self.assertEqual(self.eligibility["panel_tasks"], 60)
        self.assertEqual(self.eligibility["primary_axis_tasks"], 53)
        self.assertEqual(self.eligibility["strict_filename_sensitivity_tasks"], 48)
        self.assertIn("SCORING", self.eligibility["status"])

    def test_human_panel_is_small_balanced_and_frozen(self) -> None:
        self.assertEqual(len(self.human_panel["tasks"]), 20)
        counts = Counter(task["suite"] for task in self.human_panel["tasks"])
        self.assertEqual(counts, Counter({"General": 14, "Contracts": 6}))
        self.assertEqual(self.human_panel["comparison"], "start_vs_step_70")
        for task in self.human_panel["tasks"]:
            self.assertEqual(task["selection_hash"], HUMAN_PANEL_BUILDER.ordering_key(task))

    def test_length_is_not_labeled_as_quality(self) -> None:
        self.assertIn("not an independent quality", self.audit["interpretation"])

    def test_failures_remain_invalid(self) -> None:
        rules = " ".join(self.protocol["validity_rules"]).lower()
        self.assertIn("never become quality losses", rules)

    def test_tacit_preference_boundary_is_explicit(self) -> None:
        boundary = " ".join(self.protocol["claim_boundary"]).lower()
        self.assertIn("do not measure tacit professional preference", boundary)
        self.assertIn("articulability gap is not identified", boundary)
        self.assertIn("model-judge matrix remains locked", boundary)

    def test_scoring_is_staged_and_raw_matters_are_excluded(self) -> None:
        stages = [row["name"] for row in self.protocol["staged_scoring"]]
        self.assertEqual(
            stages,
            ["expert endpoint review", "judge calibration", "trajectory scale-up"],
        )
        excluded = " ".join(self.protocol["judge_context"]["excluded"]).lower()
        self.assertIn("raw matter documents", excluded)

    def test_release_manifest(self) -> None:
        repository = ROOT.parents[2]
        for line in (ROOT / "MANIFEST.sha256").read_text().splitlines():
            expected, relative = line.split("  ", 1)
            actual = hashlib.sha256((repository / relative).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, relative)


if __name__ == "__main__":
    unittest.main()
