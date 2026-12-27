"""Regression checks for immutable prospective outputs and selection descriptions."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from anarres_chemistry_adapter.prospective import (
    SELECTION_METHODS,
    _selection_methods,
    export_prospective_study,
)
from anarres_chemistry_adapter.source import STUDY_ROOT, ChemistrySourceError, read_json


class ProspectiveFreezeTests(unittest.TestCase):
    def test_existing_outputs_are_rejected_before_any_inputs_or_outputs_change(self) -> None:
        names = ["protocol.json"] + [f"{name}.profile-input.json" for name in SELECTION_METHODS]
        for name in names:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                original = root / name
                original.write_text("frozen sentinel\n", encoding="utf-8")
                with (
                    mock.patch("anarres_chemistry_adapter.prospective.read_jsonl") as read_tasks,
                    self.assertRaisesRegex(ChemistrySourceError, "frozen study output"),
                ):
                    export_prospective_study(
                        curated_dir=root / "curated",
                        curated_revision="a" * 40,
                        output_profiles_dir=root,
                        protocol_path=root / "protocol.json",
                        seed=1,
                        pool_size=15,
                    )
                read_tasks.assert_not_called()
                self.assertEqual(original.read_text(encoding="utf-8"), "frozen sentinel\n")
                self.assertEqual(list(root.iterdir()), [original])

    def test_default_selection_descriptions_preserve_frozen_protocol(self) -> None:
        protocol = read_json(STUDY_ROOT / "PROSPECTIVE_STUDY_PROTOCOL.json")
        self.assertEqual(
            _selection_methods(protocol["candidates"], 1200), protocol["selection_methods"]
        )

    def test_selection_descriptions_report_actual_counts_and_sampling(self) -> None:
        candidates = {
            "retroenv-difficulty-balanced-2k": {"tiers": {"easy": 5, "medium": 5, "hard": 5}},
            "retroenv-constraint-enriched-2k": {"task_count": 15, "variants": {"standard": 3}},
        }
        methods = _selection_methods(candidates, 12)
        self.assertIn("5 easy, 5 medium, and 5 hard", methods["retroenv-difficulty-balanced-2k"])
        self.assertIn("All 12", methods["retroenv-constraint-enriched-2k"])
        self.assertIn("plus 3", methods["retroenv-constraint-enriched-2k"])
        methods = _selection_methods(candidates, 100)
        self.assertIn("sample of 12", methods["retroenv-constraint-enriched-2k"])
        self.assertNotIn("All", methods["retroenv-constraint-enriched-2k"])


if __name__ == "__main__":
    unittest.main()
