"""Offline tests for the Anarres chemistry adapter CLI and prospective profiles."""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from anarres_chemistry_adapter import cli as cli_mod
from anarres_chemistry_adapter.cli import adapter_descriptor, main
from anarres_chemistry_adapter.prospective import (
    _fallback_heavy_atoms,
    compute_pool_coordinates,
    construct_candidate_pools,
    export_prospective_study,
)
from anarres_chemistry_adapter.source import (
    STUDY_ROOT,
    ChemistrySourceError,
    SealedSplitError,
    read_json,
)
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
        easy_coords = compute_pool_coordinates(pools["retroenv-easy-only-2k"])
        self.assertEqual(json.dumps(easy_coords["difficulty_tier_entropy"]), "0.0")

        self.assertEqual(_fallback_heavy_atoms("CSn1cccc1"), 7)
        self.assertEqual(_fallback_heavy_atoms("[Na+].[Cl-]"), 2)
        self.assertEqual(_fallback_heavy_atoms("[2H]C([2H])([2H])O"), 2)

        leaked = [*synthetic, {**synthetic[0], "task_id": "t_bad", "split": "heldout"}]
        with self.assertRaises(SealedSplitError):
            construct_candidate_pools(leaked, pool_size=15, seed=123)

        non_train = [*synthetic, {**synthetic[0], "task_id": "t_val", "split": "validation"}]
        with self.assertRaises(ValueError):
            construct_candidate_pools(non_train, pool_size=15, seed=123)

        with tempfile.TemporaryDirectory() as tmp:
            curated = Path(tmp) / "curated"
            (curated / "tasks-private").mkdir(parents=True)
            (curated / "tasks-private/train.jsonl").write_text(
                "\n".join(json.dumps(r) for r in synthetic) + "\n", encoding="utf-8"
            )
            with self.assertRaises(ChemistrySourceError):
                export_prospective_study(
                    curated_dir=curated,
                    curated_revision="hf:latest",
                    output_profiles_dir=Path(tmp) / "profiles",
                    protocol_path=Path(tmp) / "protocol.json",
                    pool_size=15,
                    require_rdkit=False,
                )

            failing_audit = Path(tmp) / "SOURCE_AUDIT.json"
            failing_audit.write_text(
                json.dumps(
                    {
                        "heldout_accessed": False,
                        "heldout_sealed_verified": True,
                        "non_heldout_checksums_verified": False,
                    }
                ),
                encoding="utf-8",
            )
            failing_live = Path(tmp) / "LIVE_QUALIFICATION.json"
            failing_live.write_text(
                json.dumps({"heldout_accessed": False, "all_checks_passed": False}),
                encoding="utf-8",
            )
            export_prospective_study(
                curated_dir=curated,
                curated_revision="hf:59e54ce336297dca637e0d69b6b71eddd1c6c820",
                output_profiles_dir=Path(tmp) / "profiles_fail",
                protocol_path=Path(tmp) / "protocol_fail.json",
                pool_size=15,
                require_rdkit=False,
                source_audit_path=failing_audit,
                live_qualification_path=failing_live,
            )
            prof = read_json(
                Path(tmp) / "profiles_fail" / "retroenv-easy-only-2k.profile-input.json"
            )
            statuses = {c["check_id"]: c["status"] for c in prof["qualification_checks"]}
            self.assertEqual(statuses["source-qualified"], "fail")
            self.assertEqual(statuses["verifier-live-qualified"], "fail")
            self.assertEqual(statuses["heldout-sealed"], "pass")

    def test_native_cli_inspect_and_qualify_handshake(self) -> None:
        cli_bin = REPO_ROOT / "target/debug/anarres"
        if not cli_bin.is_file():
            self.skipTest("target/debug/anarres not built")
        py_paths = os.pathsep.join(
            [
                str(REPO_ROOT / "packages/core/src"),
                str(REPO_ROOT / "packages/environments/src"),
                str(STUDY_ROOT / "src"),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp)
            shim = bin_dir / "anarres-chemistry"
            shim.write_text(
                f'#!/bin/sh\nPYTHONPATH="{py_paths}" exec "{sys.executable}" '
                '-m anarres_chemistry_adapter.cli "$@"\n',
                encoding="utf-8",
            )
            shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
            manifest = str(STUDY_ROOT / "anarres.toml")

            inspect_proc = subprocess.run(
                [str(cli_bin), "inspect", manifest, "--json"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(inspect_proc.returncode, 0, inspect_proc.stderr)
            inspected = json.loads(inspect_proc.stdout)
            self.assertTrue(inspected["source_valid"])
            self.assertTrue(inspected["qualification_ready"])

            qualify_proc = subprocess.run(
                [str(cli_bin), "qualify", manifest, "--json"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(qualify_proc.returncode, 0, qualify_proc.stderr)
            qualified = json.loads(qualify_proc.stdout)
            self.assertEqual(qualified["status"], "qualified")
            self.assertFalse(qualified["heldout_accessed"])

    def test_qualification_binds_complete_source_identity_and_requires_pin(self) -> None:
        raw_toml = (STUDY_ROOT / "anarres.toml").read_text(encoding="utf-8")
        changes = (
            ("litefold-retroenv-curated-v1", "unrelated-environment"),
            (
                "https://huggingface.co/datasets/LiteFold/RetroEnv-Curated",
                "https://example.invalid/data",
            ),
            ("59e54ce336297dca637e0d69b6b71eddd1c6c820", "0" * 40),
            ("CC-BY-4.0", "CC0-1.0"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            study_dir = Path(tmp)
            manifest = study_dir / "anarres.toml"
            for name in ("SOURCES.json", "SOURCE_AUDIT.json", "LIVE_QUALIFICATION.json"):
                (study_dir / name).write_text((STUDY_ROOT / name).read_text(), encoding="utf-8")
            for original, replacement in changes:
                with self.subTest(changed=original):
                    manifest.write_text(raw_toml.replace(original, replacement), encoding="utf-8")
                    with contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(main(["qualify-source", "--manifest", str(manifest)]), 1)
            manifest.write_text(raw_toml, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["qualify-source", "--manifest", str(manifest)]), 0)
            sources_path = study_dir / "SOURCES.json"
            sources_path.write_text(json.dumps({"artifacts": []}), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["qualify-source", "--manifest", str(manifest)]), 1)
            sources_path.unlink()
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["qualify-source", "--manifest", str(manifest)]), 1)

    def test_cli_status_verify_and_qualify_guards(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--repository", str(REPO_ROOT), "status"])
        self.assertEqual(rc, 0)
        status = json.loads(buf.getvalue())
        self.assertFalse(status["heldout_accessed"])

        verify_buf = io.StringIO()
        with contextlib.redirect_stdout(verify_buf):
            self.assertEqual(main(["--repository", str(REPO_ROOT), "verify"]), 0)
        self.assertEqual(json.loads(verify_buf.getvalue())["status"], "pass")

        qual_buf = io.StringIO()
        with contextlib.redirect_stdout(qual_buf):
            rc_qual = main(
                [
                    "--repository",
                    str(REPO_ROOT),
                    "qualify-source",
                    "--manifest",
                    str(STUDY_ROOT / "anarres.toml"),
                ]
            )
        self.assertEqual(rc_qual, 0)
        self.assertEqual(json.loads(qual_buf.getvalue())["status"], "qualified")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raw_toml = (STUDY_ROOT / "anarres.toml").read_text(encoding="utf-8")
            for bad_rev in ("hf:latest", "hf:"):
                bad_toml = raw_toml.replace("hf:59e54ce336297dca637e0d69b6b71eddd1c6c820", bad_rev)
                bad_manifest = tmp_dir / "anarres.toml"
                bad_manifest.write_text(bad_toml, encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        main(["qualify-source", "--manifest", str(bad_manifest)]),
                        1,
                    )

            isolated_manifest = tmp_dir / "isolated" / "anarres.toml"
            isolated_manifest.parent.mkdir()
            isolated_manifest.write_text(raw_toml, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    main(
                        [
                            "--repository",
                            str(REPO_ROOT),
                            "qualify-source",
                            "--manifest",
                            str(isolated_manifest),
                        ]
                    ),
                    1,
                )

            good_manifest = tmp_dir / "sub" / "anarres.toml"
            good_manifest.parent.mkdir()
            good_manifest.write_text(
                (STUDY_ROOT / "anarres.toml").read_text(encoding="utf-8"), encoding="utf-8"
            )
            bad_audit = {
                **read_json(STUDY_ROOT / "SOURCE_AUDIT.json"),
                "non_heldout_checksums_verified": False,
            }
            (good_manifest.parent / "SOURCE_AUDIT.json").write_text(
                json.dumps(bad_audit), encoding="utf-8"
            )
            (good_manifest.parent / "LIVE_QUALIFICATION.json").write_text(
                (STUDY_ROOT / "LIVE_QUALIFICATION.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    main(["qualify-source", "--manifest", str(good_manifest)]),
                    1,
                )

            tampered_dir = tmp_dir / "tampered"
            tampered_dir.mkdir()
            (tampered_dir / "anarres.toml").write_text(
                raw_toml.replace("59e54ce336297dca637e0d69b6b71eddd1c6c820", "0" * 40),
                encoding="utf-8",
            )
            for fname in ("SOURCES.json", "SOURCE_AUDIT.json", "LIVE_QUALIFICATION.json"):
                (tampered_dir / fname).write_text(
                    (STUDY_ROOT / fname).read_text(encoding="utf-8"), encoding="utf-8"
                )
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    main(["qualify-source", "--manifest", str(tampered_dir / "anarres.toml")]),
                    1,
                )

            fake_installed_root = tmp_dir / "site_packages_parent"
            fake_installed_root.mkdir()
            old_cwd = Path.cwd()
            try:
                os.chdir(REPO_ROOT)
                with (
                    mock.patch.object(cli_mod, "STUDY_ROOT", fake_installed_root),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(main(["status"]), 0)
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
