"""Offline tests for the Anarres chemistry adapter CLI and prospective profiles."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from anarres_chemistry_adapter.cli import adapter_descriptor, main
from anarres_chemistry_adapter.prospective import (
    compute_pool_coordinates,
    construct_candidate_pools,
)
from anarres_chemistry_adapter.source import STUDY_ROOT, read_json
from jsonschema import Draft202012Validator

REPO_ROOT = STUDY_ROOT.parents[2]


class AdapterAndProfilesTests(unittest.TestCase):
    def test_adapter_descriptor_validates_against_schema(self) -> None:
        schema = json.loads(
            (REPO_ROOT / "schemas/adapters/adapter-descriptor.v1.schema.json").read_text(
                encoding="utf-8"
            )
        )
        descriptor = adapter_descriptor()
        Draft202012Validator(schema).validate(descriptor)
        self.assertEqual(descriptor["executable"], "anarres-chemistry")

    def test_prospective_profiles_validate_against_schema_and_native_cli(self) -> None:
        schema = json.loads(
            (REPO_ROOT / "schemas/environments/environment-profile-input.v1.schema.json").read_text(
                encoding="utf-8"
            )
        )
        validator = Draft202012Validator(schema)
        profile_paths = sorted((STUDY_ROOT / "PROSPECTIVE_PROFILES").glob("*.profile-input.json"))
        self.assertEqual(len(profile_paths), 4)
        for path in profile_paths:
            validator.validate(read_json(path))

        cli_bin = REPO_ROOT / "target/debug/anarres"
        if cli_bin.is_file():
            with tempfile.TemporaryDirectory() as tmp:
                measured = []
                for path in profile_paths:
                    out = Path(tmp) / path.name.replace(".profile-input.json", ".profile.json")
                    proc = subprocess.run(
                        [str(cli_bin), "measure", str(path), "--output", str(out), "--force"],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    measured.append(str(out))
                design = subprocess.run(
                    [str(cli_bin), "design", *measured],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(design.returncode, 0, design.stderr)
                self.assertIn("Compatible", design.stdout)

    def test_candidate_pool_construction_and_coordinates_on_synthetic_fixture(self) -> None:
        synthetic = [
            {
                "task_id": f"t_{i}",
                "target_smiles": "CCO" if i % 2 == 0 else "c1ccccc1O",
                "max_depth": 4,
                "variant": "max_depth" if i < 12 else "standard",
                "difficulty": {"tier": ("easy", "medium", "hard")[i % 3], "min_depth": 2 + (i % 3)},
                "reference_routes": [{"steps": [{"reaction_class": f"cls_{i % 4}"}]}],
            }
            for i in range(90)
        ]
        pools = construct_candidate_pools(synthetic, pool_size=15, seed=123)
        self.assertEqual(
            set(pools),
            {
                "retroenv-easy-only-2k",
                "retroenv-difficulty-balanced-2k",
                "retroenv-reaction-diverse-2k",
                "retroenv-constraint-enriched-2k",
            },
        )
        for rows in pools.values():
            self.assertEqual(len(rows), 15)
            coords = compute_pool_coordinates(rows)
            self.assertEqual(len(coords), 8)

    def test_cli_status_returns_zero_when_live_qualification_exists(self) -> None:
        if (STUDY_ROOT / "LIVE_QUALIFICATION.json").is_file():
            self.assertEqual(main(["--repository", str(REPO_ROOT), "status"]), 0)


if __name__ == "__main__":
    unittest.main()
