#!/usr/bin/env python3
"""Construct 4 candidate training pools and export Anarres profile inputs."""

from __future__ import annotations

import argparse
from pathlib import Path

from anarres_chemistry_adapter.prospective import export_prospective_study
from anarres_chemistry_adapter.source import STUDY_ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--curated-dir", type=Path, required=True)
    parser.add_argument(
        "--curated-revision",
        default="59e54ce336297dca637e0d69b6b71eddd1c6c820",
    )
    parser.add_argument(
        "--output-profiles-dir",
        type=Path,
        default=STUDY_ROOT / "PROSPECTIVE_PROFILES",
    )
    parser.add_argument(
        "--protocol-output",
        type=Path,
        default=STUDY_ROOT / "PROSPECTIVE_STUDY_PROTOCOL.json",
    )
    parser.add_argument(
        "--source-audit",
        type=Path,
        default=STUDY_ROOT / "SOURCE_AUDIT.json",
    )
    parser.add_argument(
        "--live-qualification",
        type=Path,
        default=STUDY_ROOT / "LIVE_QUALIFICATION.json",
    )
    parser.add_argument("--pool-size", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261129)
    args = parser.parse_args()

    export_prospective_study(
        curated_dir=args.curated_dir,
        curated_revision=args.curated_revision,
        output_profiles_dir=args.output_profiles_dir,
        protocol_path=args.protocol_output,
        pool_size=args.pool_size,
        seed=args.seed,
        source_audit_path=args.source_audit,
        live_qualification_path=args.live_qualification,
    )
    print(f"Wrote {args.protocol_output} and {args.output_profiles_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
