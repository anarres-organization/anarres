"""Offline tests for RetroEnv source provenance, checksums, and sealed-split guard."""

from __future__ import annotations

import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from anarres_chemistry_adapter.source import (
    STUDY_ROOT,
    SealedSplitError,
    assert_directory_excludes_heldout,
    assert_not_heldout,
    build_source_audit,
    read_json,
)
from jsonschema import Draft202012Validator

REPO_ROOT = STUDY_ROOT.parents[2]


class SourceAndAuditTests(unittest.TestCase):
    def test_anarres_toml_matches_environment_source_schema(self) -> None:
        manifest = tomllib.loads((STUDY_ROOT / "anarres.toml").read_text(encoding="utf-8"))
        schema = json.loads(
            (REPO_ROOT / "schemas/environments/environment-source.v1.schema.json").read_text(
                encoding="utf-8"
            )
        )
        Draft202012Validator(schema).validate(manifest)
        self.assertEqual(manifest["native_format"], "openenv")
        self.assertEqual(manifest["adapter"], "chemistry")

    def test_heldout_guard_blocks_all_sealed_variants(self) -> None:
        for bad in (
            "heldout",
            "heldout300",
            "held out",
            "tasks-public/heldout.jsonl",
            "foo/held_out/a.json",
            "tasks/held_out150.jsonl",
            "splits/held-out2.jsonl",
        ):
            with self.assertRaises(SealedSplitError):
                assert_not_heldout(bad)
        assert_not_heldout("tasks-public/train.jsonl")
        assert_not_heldout("validation")

        with tempfile.TemporaryDirectory() as tmp:
            clean_dir = Path(tmp) / "curated"
            clean_dir.mkdir()
            (clean_dir / "train.jsonl").write_text("{}\n", encoding="utf-8")
            assert_directory_excludes_heldout(clean_dir)
            (clean_dir / "held_out_extra.jsonl").write_text("{}\n", encoding="utf-8")
            with self.assertRaises(SealedSplitError):
                assert_directory_excludes_heldout(clean_dir)

            secret_target = Path(tmp) / "heldout.jsonl"
            secret_target.write_text("{}\n", encoding="utf-8")
            symlink_dir = Path(tmp) / "symlink_curated"
            symlink_dir.mkdir()
            alias = symlink_dir / "alias.jsonl"
            alias.symlink_to(secret_target)
            with self.assertRaises(SealedSplitError):
                assert_not_heldout(alias)
            with self.assertRaises(SealedSplitError):
                assert_directory_excludes_heldout(symlink_dir)

    def test_checked_in_source_audit_confirms_heldout_sealed(self) -> None:
        audit = read_json(STUDY_ROOT / "SOURCE_AUDIT.json")
        self.assertTrue(audit["heldout_sealed_verified"])
        self.assertTrue(audit["non_heldout_checksums_verified"])
        self.assertEqual(audit["upstream_retroenv"]["total_tasks"], 78505)
        self.assertEqual(audit["upstream_retroenv"]["library_reactions"], 343665)
        self.assertEqual(audit["curated_retroenv"]["splits"]["heldout"]["tasks"], 300)
        for path, info in audit["file_checks"].items():
            if "heldout" in path:
                self.assertEqual(info["status"], "sealed_not_downloaded")
            else:
                self.assertTrue(info["verified_match"], f"expected verified checksum for {path}")

    def test_build_source_audit_offline_mode_preserves_counts(self) -> None:
        sources = read_json(STUDY_ROOT / "SOURCES.json")
        audit = build_source_audit(
            sources_manifest=sources,
            retroenv_manifest={"library": {"reactions": 10}, "stock": {"molecules": 5}},
            retroenv_audit={"schema": {"splits": {"train": {"tasks": 2}}}, "passed": False},
            curated_manifest={"splits": {"heldout": {"tasks": 300}}},
            curated_checksums={"sha256": {"tasks-public/heldout.jsonl": "a" * 64}},
            curated_dir=None,
        )
        self.assertTrue(audit["heldout_sealed_verified"])
        self.assertEqual(audit["sources_count"], len(sources["artifacts"]))


if __name__ == "__main__":
    unittest.main()
