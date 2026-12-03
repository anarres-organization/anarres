from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_candidate_panel.py"
SPEC = importlib.util.spec_from_file_location("build_candidate_panel", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)
FIXTURES = Path(__file__).parent / "fixtures"


class CandidatePanelTest(unittest.TestCase):
    def test_panel_is_deterministic_and_outcome_blind(self) -> None:
        first = MODULE.build_panel(FIXTURES / "mts", FIXTURES / "aci", 20, None)
        second = MODULE.build_panel(FIXTURES / "mts", FIXTURES / "aci", 20, None)
        self.assertEqual(first, second)
        self.assertFalse(first["candidate_outcomes_opened"])
        self.assertEqual(
            set(first["candidates"]),
            {"aci_full_note", "mixed_uniform", "mts_section_balanced", "mts_uniform"},
        )

    def test_error_weighted_rule_requires_complete_valid_measurements(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "measurements.jsonl"
            records = []
            for task_id in (
                "mts_dialog:train:1",
                "mts_dialog:train:2",
                "mts_dialog:train:3",
                "aci_bench:train:A1",
                "aci_bench:train:A2",
            ):
                records.append(
                    {
                        "task_id": task_id,
                        "infrastructure_valid": True,
                        "all_pass_probability": 0.5,
                        "critical_omission_rate": 0.2,
                        "unsupported_fact_rate": 0.1,
                    }
                )
            path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
            panel = MODULE.build_panel(FIXTURES / "mts", FIXTURES / "aci", 20, path)
            self.assertIn("starting_error_weighted", panel["candidates"])

    def test_invalid_infrastructure_is_not_scored_as_measurement(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "measurements.jsonl"
            path.write_text(
                json.dumps({"task_id": "mts_dialog:train:1", "infrastructure_valid": False}) + "\n"
            )
            with self.assertRaisesRegex(ValueError, "invalid infrastructure"):
                MODULE.load_measurements(path)


if __name__ == "__main__":
    unittest.main()
