#!/usr/bin/env python3
"""Analyze released RetroEnv GRPO checkpoints and frontier evaluations."""

from __future__ import annotations

import argparse
from pathlib import Path

from anarres_chemistry_adapter.retrospective import build_retrospective_bridge
from anarres_chemistry_adapter.source import STUDY_ROOT, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollouts-dir", type=Path, required=True)
    parser.add_argument("--curated-dir", type=Path, required=True)
    parser.add_argument("--fineenvs-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=STUDY_ROOT / "RETROSPECTIVE_BRIDGE.json")
    args = parser.parse_args()

    payload = build_retrospective_bridge(
        rollouts_dir=args.rollouts_dir,
        curated_dir=args.curated_dir,
        fineenvs_repo_dir=args.fineenvs_dir,
    )
    write_json(args.output, payload)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
