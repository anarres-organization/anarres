#!/usr/bin/env python3
"""Checks the independently reproduced public Marin loop measurements."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_reproducer():
    spec = importlib.util.spec_from_file_location(
        "measure_public_loop_sources", HERE / "measure_public_loop_sources.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load public loop reproducer")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PublicLoopSourceMeasurementsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.measurement = json.loads(
            (HERE / "MOCHI_PUBLIC_LOOP_SOURCE_MEASUREMENTS.json").read_text(encoding="utf-8")
        )
        cls.readiness = json.loads(
            (HERE / "MOCHI_LOOP_CANDIDATE_READINESS.json").read_text(encoding="utf-8")
        )
        cls.reproducer = load_reproducer()

    def test_reproduced_totals_match_the_pinned_public_audit(self) -> None:
        self.assertEqual(
            self.measurement["totals"],
            {
                "explicit_wait_after_unchanged": 108,
                "kept": 10398,
                "noop_after_unchanged": 1690,
                "noop_run_8": 122,
                "noop_run_8_flagged": 30,
                "wait_run_8": 11,
            },
        )
        self.assertEqual(len(self.measurement["source"]["row_groups"]), 15)
        self.assertEqual(len(self.measurement["source"]["revision"]), 40)

    def test_empty_noop_and_explicit_wait_are_not_collapsed(self) -> None:
        empty = {
            "role": "assistant",
            "content": json.dumps({"commands": [], "task_complete": False}),
        }
        wait = {
            "role": "assistant",
            "content": json.dumps({"commands": [{"keystrokes": ""}], "task_complete": False}),
        }
        empty_turn, wait_turn = self.reproducer._turns([empty, wait])
        self.assertTrue(empty_turn["empty"])
        self.assertFalse(empty_turn["explicit_wait"])
        self.assertFalse(wait_turn["empty"])
        self.assertTrue(wait_turn["explicit_wait"])

    def test_strict_terminus_conversion_matches_the_source_boundary(self) -> None:
        wrapped = [
            {
                "role": "assistant",
                "content": '<think>{"commands": [], "task_complete": true}</think>',
            }
        ]
        self.assertIsNotNone(self.reproducer._convert(wrapped))
        malformed_reasoning = [
            {
                "role": "assistant",
                "content": '<think>unfinished {"commands": [], "task_complete": true}',
            }
        ]
        self.assertIsNone(self.reproducer._convert(malformed_reasoning))

    def test_candidate_panel_remains_blocked(self) -> None:
        self.assertFalse(self.readiness["candidate_panel_ready"])
        self.assertFalse(self.readiness["execution_authorized"])
        self.assertIn("do not freeze", self.readiness["decision"])
        self.assertIn("false positives", " ".join(self.readiness["next_measurements"]))

    def test_derived_rates_do_not_claim_unmeasured_recall(self) -> None:
        measurement = self.readiness["independent_measurement"]
        derived = measurement["derived_observations"]
        self.assertAlmostEqual(derived["noop_run_8_fraction"], 122 / 10398, places=10)
        self.assertAlmostEqual(
            derived["detector_fire_fraction_within_noop_run_8_set"], 30 / 122, places=10
        )
        self.assertIn("not detector recall", measurement["interpretation"])


if __name__ == "__main__":
    unittest.main()
