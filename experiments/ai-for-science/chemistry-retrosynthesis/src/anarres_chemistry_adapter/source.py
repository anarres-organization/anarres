"""Source provenance, SHA-256 checks, and sealed-split guards for RetroEnv."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ADAPTER_NAME = "chemistry"
ADAPTER_VERSION = "0.1.0"
SOURCE_FORMAT = "openenv"
STUDY_ROOT = Path(__file__).resolve().parents[2]
SEALED_SPLIT_NAMES = frozenset({"heldout", "heldout300", "held_out"})


class SealedSplitError(ValueError):
    """Raised when code attempts to open or inspect a sealed held-out split."""


class ChemistrySourceError(ValueError):
    """Raised when pinned source metadata or checksums fail validation."""


def assert_not_heldout(label_or_path: str | Path) -> None:
    """Reject any path or split identifier touching sealed held-out tasks."""

    text = str(label_or_path).lower()
    parts = {part.removesuffix(".jsonl") for part in Path(text).parts}
    if text in SEALED_SPLIT_NAMES or parts & SEALED_SPLIT_NAMES or "heldout" in text:
        raise SealedSplitError(f"refusing access to sealed held-out split: {label_or_path}")


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest for an existing file."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    """Load a JSON object from disk."""

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ChemistrySourceError(f"expected a JSON object in {path}")
    return data


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a non-heldout JSONL file after checking the sealed-split guard."""

    assert_not_heldout(path)
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
    return rows


def verify_non_heldout_checksums(
    curated_dir: Path, checksums: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """Verify SHA-256 digests for downloaded non-heldout files in RetroEnv-Curated."""

    results: dict[str, dict[str, Any]] = {}
    for rel_path, expected in sorted(checksums.items()):
        if "heldout" in rel_path.lower():
            local_exists = (curated_dir / rel_path).exists()
            results[rel_path] = {
                "expected_sha256": expected,
                "status": "sealed_not_downloaded" if not local_exists else "violation_present",
                "verified_match": False,
            }
            continue
        target = curated_dir / rel_path
        if not target.is_file():
            results[rel_path] = {
                "expected_sha256": expected,
                "status": "missing",
                "verified_match": False,
            }
            continue
        observed = sha256_file(target)
        results[rel_path] = {
            "expected_sha256": expected,
            "observed_sha256": observed,
            "size_bytes": target.stat().st_size,
            "status": "verified" if observed == expected else "mismatch",
            "verified_match": observed == expected,
        }
    return results


def _unverified_checksums(checksum_map: dict[str, str]) -> dict[str, dict[str, Any]]:
    return {
        rel: {
            "expected_sha256": digest,
            "status": "sealed_not_downloaded" if "heldout" in rel else "pinned_only",
            "verified_match": False,
        }
        for rel, digest in sorted(checksum_map.items())
    }


def _upstream_summary(
    retroenv_manifest: dict[str, Any], retroenv_audit: dict[str, Any]
) -> dict[str, Any]:
    splits = retroenv_audit.get("schema", {}).get("splits", {})
    library = retroenv_manifest.get("library", {})
    solvability = retroenv_audit.get("solvability", {})
    return {
        "splits": splits,
        "total_tasks": sum(item["tasks"] for item in splits.values()),
        "library_reactions": library.get("reactions"),
        "train_visible_reactions": library.get("train_visible_reactions"),
        "templates": library.get("templates"),
        "stock_molecules": retroenv_manifest.get("stock", {}).get("molecules"),
        "audit_passed": retroenv_audit.get("passed"),
        "leakage_failures": retroenv_audit.get("leakage", {}).get("failures", []),
        "pre_v8_probes": retroenv_audit.get("probes", {}),
        "solvability_checked": solvability.get("checked"),
        "solvability_failures": solvability.get("failure_count"),
    }


def build_source_audit(
    *,
    sources_manifest: dict[str, Any],
    retroenv_manifest: dict[str, Any],
    retroenv_audit: dict[str, Any],
    curated_manifest: dict[str, Any],
    curated_checksums: dict[str, str],
    curated_dir: Path | None = None,
) -> dict[str, Any]:
    """Assemble the compact machine-readable source audit without opening heldout."""

    checksum_map = curated_checksums.get("sha256", curated_checksums)
    file_checks = (
        verify_non_heldout_checksums(curated_dir, checksum_map)
        if curated_dir is not None
        else _unverified_checksums(checksum_map)
    )
    heldout_ok = all(
        v["status"] == "sealed_not_downloaded" for k, v in file_checks.items() if "heldout" in k
    )
    non_heldout_ok = curated_dir is not None and all(
        v["verified_match"] for k, v in file_checks.items() if "heldout" not in k
    )
    return {
        "schema_version": "anarres.chemistry.source-audit.v1",
        "sources_count": len(sources_manifest.get("artifacts", [])),
        "heldout_sealed_verified": heldout_ok,
        "non_heldout_checksums_verified": non_heldout_ok,
        "upstream_retroenv": _upstream_summary(retroenv_manifest, retroenv_audit),
        "curated_retroenv": {
            "splits": curated_manifest.get("splits", {}),
            "train_variant_summary": curated_manifest.get("summary", {}).get("train", {}),
            "heldout_selection": curated_manifest.get("curated", {})
            .get("selections", {})
            .get("heldout", {}),
        },
        "file_checks": file_checks,
        "contamination_caveat": (
            "Tasks derive from PaRoutes v2 and USPTO patents (CC-BY-4.0 / CC0-1.0); "
            "known routes are public, and RetroEnv hides a train task's own precedents "
            "from tools only when task.split == 'train'."
        ),
    }
