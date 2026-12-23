#!/usr/bin/env python3
"""Run live deterministic CPU qualification on RetroEnv (non-heldout splits only)."""

from __future__ import annotations

import argparse
from pathlib import Path

from anarres_chemistry_adapter.qualification import run_live_cpu_qualification
from anarres_chemistry_adapter.source import STUDY_ROOT, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-dir", type=Path, required=True)
    parser.add_argument("--fineenvs-dir", type=Path, required=True)
    parser.add_argument("--sample-size", type=int, default=24)
    parser.add_argument("--output", type=Path, default=STUDY_ROOT / "LIVE_QUALIFICATION.json")
    args = parser.parse_args()

    result = run_live_cpu_qualification(
        benchmark_dir=args.benchmark_dir,
        fineenvs_repo_dir=args.fineenvs_dir,
        sample_size=args.sample_size,
    )
    write_json(args.output, result)
    print(f"Wrote {args.output} (all_checks_passed={result['all_checks_passed']})")
    return 0 if result["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
