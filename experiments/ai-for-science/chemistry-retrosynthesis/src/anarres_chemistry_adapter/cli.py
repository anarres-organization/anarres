"""Anarres CLI entry point for the RetroEnv chemistry retrosynthesis subproject."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from anarres.core import consume_adapter_invocation

from .source import ADAPTER_NAME, ADAPTER_VERSION, SOURCE_FORMAT, STUDY_ROOT, read_json

DESCRIPTOR_FLAG = "--anarres-adapter-descriptor"


def adapter_descriptor() -> dict[str, Any]:
    """Return the versioned Anarres adapter descriptor without reading data."""

    return {
        "schema_version": "anarres.adapter-descriptor.v1",
        "name": ADAPTER_NAME,
        "version": ADAPTER_VERSION,
        "protocol_version": 2,
        "domain": "chemistry-retrosynthesis",
        "executable": "anarres-chemistry",
        "profile_schema_versions": ["anarres.environment-profile-input.v1"],
        "capabilities": [
            "qualify-source",
            "retrospective",
            "source-digest",
            "status",
            "verify",
        ],
        "measurement_contracts": ["retroenv-curated-train-pool-v1"],
        "source_formats": [SOURCE_FORMAT],
    }


def _study_root(explicit: Path | None = None) -> Path:
    if explicit is None:
        return STUDY_ROOT
    candidate = explicit / "experiments/ai-for-science/chemistry-retrosynthesis"
    return candidate if candidate.is_dir() else explicit


def _status_payload(study_dir: Path) -> dict[str, Any]:
    audit = read_json(study_dir / "SOURCE_AUDIT.json")
    live = read_json(study_dir / "LIVE_QUALIFICATION.json")
    retro = read_json(study_dir / "RETROSPECTIVE_BRIDGE.json")
    proto = read_json(study_dir / "PROSPECTIVE_STUDY_PROTOCOL.json")
    return {
        "domain": "chemistry-retrosynthesis",
        "heldout_sealed_verified": audit["heldout_sealed_verified"],
        "live_qualification_passed": live["all_checks_passed"],
        "retrospective_checkpoints": retro["checkpoint_trajectory_summary"]["total_checkpoints"],
        "prospective_candidates": sorted(proto["candidates"]),
        "prospective_status": proto["status"],
    }


def _qualify_payload(study_dir: Path) -> dict[str, Any]:
    return {
        "source_audit": read_json(study_dir / "SOURCE_AUDIT.json"),
        "live_qualification": read_json(study_dir / "LIVE_QUALIFICATION.json"),
    }


def main(argv: list[str] | None = None) -> int:
    """Execute the Anarres chemistry adapter CLI."""

    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args == [DESCRIPTOR_FLAG]:
        print(json.dumps(adapter_descriptor(), indent=2))
        return 0
    args_list = consume_adapter_invocation(raw_args, expected_name=ADAPTER_NAME)

    parser = argparse.ArgumentParser(prog="anarres-chemistry")
    parser.add_argument("--repository", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("status", "qualify-source", "retrospective", "verify"):
        sub.add_parser(cmd)

    parsed = parser.parse_args(args_list)
    study_dir = _study_root(parsed.repository)
    handlers = {
        "status": lambda: _status_payload(study_dir),
        "qualify-source": lambda: _qualify_payload(study_dir),
        "retrospective": lambda: read_json(study_dir / "RETROSPECTIVE_BRIDGE.json"),
        "verify": lambda: _status_payload(study_dir),
    }
    print(json.dumps(handlers[parsed.command](), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
