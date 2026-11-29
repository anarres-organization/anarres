"""Anarres CLI entry point for the RetroEnv chemistry retrosynthesis subproject."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

from anarres.core import consume_adapter_invocation
from anarres.environments import write_profile_input

from .source import (
    ADAPTER_NAME,
    ADAPTER_VERSION,
    SOURCE_FORMAT,
    STUDY_ROOT,
    ChemistrySourceError,
    SealedSplitError,
    assert_not_heldout,
    is_heldout_identifier,
    read_json,
    sha256_file,
)

DESCRIPTOR_FLAG = "--anarres-adapter-descriptor"
DOMAIN_NAME = "chemistry-retrosynthesis"
EXPECTED_MANIFEST_KEYS = frozenset(
    {
        "schema_version",
        "environment_id",
        "domain",
        "adapter",
        "adapter_version",
        "native_format",
        "source",
    }
)


def adapter_descriptor() -> dict[str, Any]:
    """Return the versioned Anarres adapter descriptor without reading data."""

    return {
        "schema_version": "anarres.adapter-descriptor.v1",
        "name": ADAPTER_NAME,
        "version": ADAPTER_VERSION,
        "protocol_version": 2,
        "domain": DOMAIN_NAME,
        "executable": "anarres-chemistry",
        "profile_schema_versions": ["anarres.environment-profile-input.v1"],
        "capabilities": [
            "profile",
            "retrospective",
            "source-qualification",
            "status",
            "verify",
        ],
        "measurement_contracts": ["retroenv-curated-train-pool-v1"],
        "source_formats": [SOURCE_FORMAT],
    }


def _study_root(explicit: Path | None = None) -> Path:
    if explicit is None:
        return STUDY_ROOT
    resolved = explicit.resolve()
    candidate = resolved / "experiments/ai-for-science/chemistry-retrosynthesis"
    return candidate if candidate.is_dir() else resolved


def _status_payload(study_dir: Path) -> dict[str, Any]:
    audit = read_json(study_dir / "SOURCE_AUDIT.json")
    live = read_json(study_dir / "LIVE_QUALIFICATION.json")
    retro = read_json(study_dir / "RETROSPECTIVE_BRIDGE.json")
    proto = read_json(study_dir / "PROSPECTIVE_STUDY_PROTOCOL.json")
    return {
        "domain": DOMAIN_NAME,
        "heldout_accessed": False,
        "heldout_sealed_verified": audit["heldout_sealed_verified"],
        "live_qualification_passed": live["all_checks_passed"],
        "retrospective_checkpoints": retro["checkpoint_trajectory_summary"]["total_checkpoints"],
        "prospective_candidates": sorted(proto["candidates"]),
        "prospective_status": proto["status"],
    }


def _validate_manifest_envelope(manifest_path: Path) -> tuple[dict[str, Any], Path | None]:
    assert_not_heldout(manifest_path)
    if manifest_path.name != "anarres.toml" or not manifest_path.is_file():
        raise ChemistrySourceError(f"environment source manifest is missing: {manifest_path}")
    data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    source = data.get("source")
    if set(data) != EXPECTED_MANIFEST_KEYS or not isinstance(source, dict):
        raise ChemistrySourceError("environment source manifest has invalid structure")
    checks = (
        (data["schema_version"] == "anarres.environment-source.v1", "unsupported schema_version"),
        (data["adapter"] == ADAPTER_NAME, "manifest adapter mismatch"),
        (data["adapter_version"] == ADAPTER_VERSION, "manifest adapter_version mismatch"),
        (data["domain"] == DOMAIN_NAME, "manifest domain mismatch"),
        (data["native_format"] == SOURCE_FORMAT, "manifest native_format mismatch"),
        (set(source) == {"uri", "revision", "license"}, "manifest source identity incomplete"),
    )
    for ok, msg in checks:
        if not ok:
            raise ChemistrySourceError(msg)
    uri = str(source["uri"]).strip()
    assert_not_heldout(uri)
    if "://" in uri:
        return data, None
    local_source = (manifest_path.parent / uri).resolve()
    assert_not_heldout(local_source)
    if not local_source.exists():
        raise ChemistrySourceError(f"local native source does not exist: {local_source}")
    return data, local_source


def _qualify_payload(study_dir: Path, manifest_path: Path | None = None) -> dict[str, Any]:
    target_dir = study_dir
    envelope: dict[str, Any] = {}
    if manifest_path is not None:
        data, local_source = _validate_manifest_envelope(manifest_path.resolve())
        if local_source is not None:
            for child in local_source.rglob("*"):
                if is_heldout_identifier(child.relative_to(local_source)):
                    raise SealedSplitError(f"sealed heldout file present in source: {child}")
        if (manifest_path.parent / "SOURCE_AUDIT.json").is_file():
            target_dir = manifest_path.parent
        envelope = {
            "environment_id": data["environment_id"],
            "native_format": data["native_format"],
            "source_revision": data["source"]["revision"],
            "source_license": data["source"]["license"],
        }
    audit = read_json(target_dir / "SOURCE_AUDIT.json")
    live = read_json(target_dir / "LIVE_QUALIFICATION.json")
    if not audit.get("heldout_sealed_verified") or live.get("heldout_accessed") is not False:
        raise ChemistrySourceError("source qualification violated heldout boundary")
    return {
        "status": "qualified",
        "heldout_accessed": False,
        **envelope,
        "source_audit": audit,
        "live_qualification": live,
    }


def _export_profiles(study_dir: Path, output_dir: Path, *, force: bool) -> dict[str, Any]:
    assert_not_heldout(output_dir)
    proto = read_json(study_dir / "PROSPECTIVE_STUDY_PROTOCOL.json")
    outputs: list[str] = []
    for name in sorted(proto["candidates"]):
        profile_name = proto["candidates"][name]["profile_file"]
        profile = read_json(study_dir / "PROSPECTIVE_PROFILES" / profile_name)
        dest = output_dir / profile_name
        write_profile_input(dest, profile, force=force)
        outputs.append(str(dest))
    return {
        "status": "exported",
        "profile_count": len(outputs),
        "outputs": outputs,
        "heldout_accessed": False,
    }


def _verify_candidate_profile(study_dir: Path, name: str, candidate: dict[str, Any]) -> str:
    profile_path = study_dir / "PROSPECTIVE_PROFILES" / candidate["profile_file"]
    profile = read_json(profile_path)
    attrs = profile.get("attributes", {})
    coords = {item["name"]: item["value"] for item in profile.get("coordinates", [])}
    valid = (
        profile.get("schema_version") == "anarres.environment-profile-input.v1"
        and profile.get("environment_id") == name
        and attrs.get("heldout_accessed") is False
        and attrs.get("membership_sha256") == candidate["membership_sha256"]
        and coords == candidate["coordinates"]
    )
    if not valid:
        raise ChemistrySourceError(f"profile record {profile_path.name} failed consistency check")
    return f"sha256:{sha256_file(profile_path)}"


def _verify_payload(study_dir: Path) -> dict[str, Any]:
    audit = read_json(study_dir / "SOURCE_AUDIT.json")
    live = read_json(study_dir / "LIVE_QUALIFICATION.json")
    retro = read_json(study_dir / "RETROSPECTIVE_BRIDGE.json")
    proto = read_json(study_dir / "PROSPECTIVE_STUDY_PROTOCOL.json")
    invariants = (
        audit.get("heldout_accessed") is False,
        audit.get("heldout_sealed_verified") is True,
        audit.get("non_heldout_checksums_verified") is True,
        live.get("heldout_accessed") is False,
        live.get("all_checks_passed") is True,
        retro.get("heldout_accessed") is False,
        retro.get("evidence_status") == "retrospective_only",
        proto.get("heldout_accessed") is False,
    )
    if not all(invariants):
        raise ChemistrySourceError("study verification invariants failed")
    digests = {
        candidate["profile_file"]: _verify_candidate_profile(study_dir, name, candidate)
        for name, candidate in sorted(proto["candidates"].items())
    }
    return {
        **_status_payload(study_dir),
        "status": "pass",
        "profile_digests": digests,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="anarres-chemistry")
    parser.add_argument("--repository", type=Path, default=None)
    parser.add_argument("--json", action="store_true", default=False)
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("status", "qualify-source", "profile", "retrospective", "verify"):
        subparser = sub.add_parser(cmd)
        subparser.add_argument("--repository", type=Path, default=argparse.SUPPRESS)
        subparser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if cmd == "qualify-source":
            subparser.add_argument("--manifest", type=Path, default=None)
        if cmd == "profile":
            subparser.add_argument("--output-dir", type=Path, required=True)
            subparser.add_argument("--force", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the Anarres chemistry adapter CLI."""

    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args == [DESCRIPTOR_FLAG]:
        print(json.dumps(adapter_descriptor(), indent=2, sort_keys=True))
        return 0
    try:
        args_list = consume_adapter_invocation(raw_args, expected_name=ADAPTER_NAME)
        parsed = _build_parser().parse_args(args_list)
        study_dir = _study_root(parsed.repository)
        handlers = {
            "status": lambda: _status_payload(study_dir),
            "qualify-source": lambda: _qualify_payload(study_dir, parsed.manifest),
            "profile": lambda: _export_profiles(study_dir, parsed.output_dir, force=parsed.force),
            "retrospective": lambda: read_json(study_dir / "RETROSPECTIVE_BRIDGE.json"),
            "verify": lambda: _verify_payload(study_dir),
        }
        print(json.dumps(handlers[parsed.command](), indent=2))
        return 0
    except (ChemistrySourceError, SealedSplitError, FileExistsError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
