#!/usr/bin/env python3
"""Tests for richer JudgmentBench measurements and their public artifacts."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / "scripts" / "build_judgmentbench_richer_features.py"
SPEC = importlib.util.spec_from_file_location("richer_features", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class RicherFeatureTests(unittest.TestCase):
    def test_effective_coverage(self) -> None:
        self.assertEqual(MODULE._effective_coverage([1.0, 1.0]), 1.0)
        self.assertEqual(MODULE._effective_coverage([1.0, 0.0]), 0.5)
        self.assertEqual(MODULE._effective_coverage([0.0, 0.0]), 0.0)

    def test_lexical_divergence(self) -> None:
        identical = MODULE._pairwise_lexical_divergence(
            ["legal analysis applies authority", "legal analysis applies authority"]
        )
        separate = MODULE._pairwise_lexical_divergence(
            ["legal analysis applies authority", "client negotiation changes strategy"]
        )
        self.assertEqual(identical, 0.0)
        self.assertGreater(separate, identical)

    def test_public_artifacts_preserve_abstention(self) -> None:
        features = json.loads(
            (ROOT / "data" / "judgmentbench-richer-preoutcome-features.json").read_text()
        )
        model = json.loads(
            (ROOT / "data" / "judgmentbench-richer-model-development.json").read_text()
        )
        self.assertEqual(len(features["tasks"]), 30)
        self.assertEqual(features["autograder_count"], 8)
        self.assertEqual(model["profile"], "richer")
        self.assertEqual(model["freeze_decision"], "ABSTAIN_NO_SCORE_FREEZE")
        self.assertGreater(
            model["metrics"]["richer_primary"]["brier"],
            model["metrics"]["task_mean"]["brier"],
        )

    def test_public_stress_tests_do_not_establish_transfer(self) -> None:
        freeze = json.loads(
            (ROOT / "data" / "judgmentbench-public-stress-test-freeze.json").read_text()
        )
        results = json.loads(
            (ROOT / "data" / "judgmentbench-public-stress-test-results.json").read_text()
        )
        self.assertEqual(len(freeze["frozen_task_rankings"]), 30)
        exact = results["tests"]["exact_output_attorney_rubric_preference_disagreement"]
        length = results["tests"]["attorney_length_intervention_flip_away_from_excellent"]
        mixed = results["tests"]["mixed_quality_model_rubric_preference_disagreement"]
        self.assertEqual(exact["comparisons"], 97)
        self.assertEqual(exact["events"], 50)
        self.assertEqual(length["comparisons"], 300)
        self.assertEqual(length["events"], 121)
        self.assertEqual(mixed["comparisons"], 1224)
        for test in (exact, length, mixed):
            self.assertLess(
                test["top_20pct_event_capture"],
                test["uninformative_top_20pct_capture"],
            )


if __name__ == "__main__":
    unittest.main()
