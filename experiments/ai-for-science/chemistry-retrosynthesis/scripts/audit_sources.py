#!/usr/bin/env python3
"""Audit pinned RetroEnv upstream manifests and non-heldout checksums."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from anarres_chemistry_adapter.source import STUDY_ROOT, build_source_audit, read_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=STUDY_ROOT / "SOURCES.json")
    parser.add_argument("--retroenv-manifest", type=Path, required=True)
    parser.add_argument("--retroenv-audit", type=Path, required=True)
    parser.add_argument("--curated-manifest", type=Path, required=True)
    parser.add_argument("--curated-checksums", type=Path, required=True)
    parser.add_argument("--curated-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=STUDY_ROOT / "SOURCE_AUDIT.json")
    args = parser.parse_args()

    payload = build_source_audit(
        sources_manifest=read_json(args.sources),
        retroenv_manifest=read_json(args.retroenv_manifest),
        retroenv_audit=read_json(args.retroenv_audit),
        curated_manifest=read_json(args.curated_manifest),
        curated_checksums=read_json(args.curated_checksums),
        curated_dir=args.curated_dir,
    )
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
