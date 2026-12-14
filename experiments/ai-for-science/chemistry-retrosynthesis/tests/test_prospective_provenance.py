"""Ensure prospective qualification applies to the actual training source."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from anarres_chemistry_adapter.prospective import export_prospective_study
from anarres_chemistry_adapter.source import CURATED_DATASET_URI, CURATED_LICENSE, read_json

REVISION = "a" * 40


def _write_fixture(root: Path) -> tuple[Path, dict, dict]:
    curated_dir = root / "curated"
    train_file = curated_dir / "tasks-private" / "train.jsonl"
    train_file.parent.mkdir(parents=True)
    rows = [
        {
            "task_id": f"synthetic_{i}",
            "target_smiles": "CCO",
            "max_depth": 4,
            "variant": "standard",
            "difficulty": {"tier": ("easy", "medium", "hard")[i % 3], "min_depth": 2},
            "reference_routes": [{"steps": [{"reaction_class": f"class_{i % 4}"}]}],
        }
        for i in range(90)
    ]
    train_file.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    digest = hashlib.sha256(train_file.read_bytes()).hexdigest()
    audit = {
        "heldout_accessed": False,
        "heldout_sealed_verified": True,
        "non_heldout_checksums_verified": True,
        "file_checks": {
            "tasks-private/train.jsonl": {
                "status": "verified",
                "verified_match": True,
                "expected_sha256": digest,
                "observed_sha256": digest,
            }
        },
    }
    sources = {
        "artifacts": [
            {
                "id": "LiteFold/RetroEnv-Curated",
                "uri": CURATED_DATASET_URI,
                "revision": REVISION,
                "license": CURATED_LICENSE,
            }
        ]
    }
    (root / "LIVE_QUALIFICATION.json").write_text(
        json.dumps({"heldout_accessed": False, "all_checks_passed": True}), encoding="utf-8"
    )
    return curated_dir, audit, sources


def _export_checks(root: Path, curated_dir: Path, revision: str) -> dict[str, dict]:
    export_prospective_study(
        curated_dir=curated_dir,
        curated_revision=revision,
        output_profiles_dir=root / "profiles",
        protocol_path=root / "protocol.json",
        source_audit_path=root / "SOURCE_AUDIT.json",
        live_qualification_path=root / "LIVE_QUALIFICATION.json",
        pool_size=15,
        require_rdkit=False,
    )
    profile = read_json(root / "profiles" / "retroenv-easy-only-2k.profile-input.json")
    return {check["check_id"]: check for check in profile["qualification_checks"]}


class ProspectiveProvenanceTests(unittest.TestCase):
    def test_matching_training_bytes_and_pin_preserve_passing_qualification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            curated, audit, sources = _write_fixture(root)
            (root / "SOURCE_AUDIT.json").write_text(json.dumps(audit), encoding="utf-8")
            (root / "SOURCES.json").write_text(json.dumps(sources), encoding="utf-8")
            checks = _export_checks(root, curated, f"hf:{REVISION}")
            self.assertTrue(all(check["status"] == "pass" for check in checks.values()))

    def test_unbound_source_exports_failed_qualification(self) -> None:
        cases = (
            "changed_bytes",
            "wrong_revision",
            "missing_sources",
            "missing_pin",
            "wrong_uri",
            "wrong_license",
            "wrong_expected_digest",
            "wrong_observed_digest",
            "unverified_status",
            "unverified_match",
        )
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                curated, audit, sources = _write_fixture(root)
                revision = "b" * 40 if case == "wrong_revision" else REVISION
                self._alter_fixture(case, curated, audit, sources)
                (root / "SOURCE_AUDIT.json").write_text(json.dumps(audit), encoding="utf-8")
                if case != "missing_sources":
                    (root / "SOURCES.json").write_text(json.dumps(sources), encoding="utf-8")
                checks = _export_checks(root, curated, revision)
                for check_id in ("source-qualified", "verifier-live-qualified"):
                    self.assertEqual(checks[check_id]["status"], "fail")
                    self.assertIn("does not match", checks[check_id]["summary"])
                self.assertEqual(checks["heldout-sealed"]["status"], "pass")

    @staticmethod
    def _alter_fixture(case: str, curated: Path, audit: dict, sources: dict) -> None:
        if case == "changed_bytes":
            train_file = curated / "tasks-private" / "train.jsonl"
            train_file.write_text(train_file.read_text().replace("CCO", "CCN"), encoding="utf-8")
        if case == "missing_pin":
            sources["artifacts"] = []
        if case == "wrong_uri":
            sources["artifacts"][0]["uri"] = "https://example.invalid/unrelated"
        if case == "wrong_license":
            sources["artifacts"][0]["license"] = "CC0-1.0"
        changes = {
            "wrong_expected_digest": ("expected_sha256", "0" * 64),
            "wrong_observed_digest": ("observed_sha256", "0" * 64),
            "unverified_status": ("status", "mismatch"),
            "unverified_match": ("verified_match", False),
        }
        if case in changes:
            key, value = changes[case]
            audit["file_checks"]["tasks-private/train.jsonl"][key] = value


if __name__ == "__main__":
    unittest.main()
