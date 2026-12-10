"""Offline tests for RetroEnv source provenance, checksums, and sealed-split guard."""

from __future__ import annotations

import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from anarres_chemistry_adapter.source import (
    STUDY_ROOT,
    ChemistrySourceError,
    SealedSplitError,
    assert_directory_excludes_heldout,
    assert_not_heldout,
    build_source_audit,
    read_json,
    verify_non_heldout_checksums,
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
                assert_not_heldout(str(alias))
            with self.assertRaises(SealedSplitError):
                assert_directory_excludes_heldout(symlink_dir)

            heldout_dir = Path(tmp) / "sealed_heldout_dir"
            heldout_dir.mkdir()
            (heldout_dir / "clean.jsonl").write_text("{}\n", encoding="utf-8")
            parent_link = Path(tmp) / "innocent_link"
            parent_link.symlink_to(heldout_dir)
            with self.assertRaises(SealedSplitError):
                assert_not_heldout(parent_link / "clean.jsonl")

            nested_secret_dir = Path(tmp) / "external_cache"
            nested_secret_dir.mkdir()
            (nested_secret_dir / "heldout.jsonl").write_text("{}\n", encoding="utf-8")
            wrapper_dir = Path(tmp) / "wrapper_curated"
            wrapper_dir.mkdir()
            (wrapper_dir / "sub").symlink_to(nested_secret_dir)
            with self.assertRaises(SealedSplitError):
                assert_directory_excludes_heldout(wrapper_dir)

            broken_dir = Path(tmp) / "broken_curated"
            broken_dir.mkdir()
            broken_link = broken_dir / "dangling.jsonl"
            broken_link.symlink_to(Path(tmp) / "nonexistent_heldout.jsonl")
            with self.assertRaises(SealedSplitError):
                assert_not_heldout(broken_link)
            with self.assertRaises(SealedSplitError):
                assert_directory_excludes_heldout(broken_dir)

    def test_heldout_guard_checks_cwd_and_intermediate_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sealed_dir = root / "heldout-synthetic"
            sealed_dir.mkdir()
            original_cwd = Path.cwd()
            try:
                os.chdir(sealed_dir)
                with self.assertRaises(SealedSplitError):
                    assert_not_heldout(Path("innocent.json"))
                with self.assertRaises(SealedSplitError):
                    assert_directory_excludes_heldout(Path("."))
            finally:
                os.chdir(original_cwd)

            blob = root / "blob"
            blob.write_text("synthetic fixture", encoding="utf-8")
            sealed_link = root / "heldout.jsonl"
            sealed_link.symlink_to(blob)
            middle = root / "middle"
            middle.symlink_to(sealed_link)
            alias = root / "alias"
            alias.symlink_to(middle)
            with (
                patch.object(Path, "read_text", side_effect=AssertionError("unexpected read")),
                self.assertRaises(SealedSplitError),
            ):
                read_json(alias)

    def test_heldout_guard_fails_closed_on_uninspectable_paths(self) -> None:
        with (
            patch.object(Path, "resolve", side_effect=OSError("permission denied")),
            self.assertRaises(ChemistrySourceError),
        ):
            assert_not_heldout(Path("innocent.json"))
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)

            def failed_walk(*args: object, **kwargs: object) -> tuple:
                kwargs["onerror"](PermissionError("permission denied"))
                return ()

            with (
                patch("anarres_chemistry_adapter.source.os.walk", side_effect=failed_walk),
                self.assertRaises(ChemistrySourceError),
            ):
                assert_directory_excludes_heldout(directory)

    def test_checksum_paths_cannot_escape_curated_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            curated = root / "curated"
            curated.mkdir()
            outside = root / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            (curated / "alias.json").symlink_to(outside)
            with patch.object(Path, "open", side_effect=AssertionError("unexpected open")):
                for invalid in ("../outside.json", str(outside), "alias.json"):
                    with self.subTest(path=invalid), self.assertRaises(ChemistrySourceError):
                        verify_non_heldout_checksums(curated, {invalid: "0" * 64})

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
        self.assertFalse(audit["heldout_sealed_verified"])
        self.assertEqual(audit["sources_count"], len(sources["artifacts"]))


if __name__ == "__main__":
    unittest.main()
