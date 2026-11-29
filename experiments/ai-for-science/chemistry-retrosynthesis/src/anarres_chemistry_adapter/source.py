"""Source provenance, SHA-256 checks, and sealed-split guards for RetroEnv."""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TypeVar

ADAPTER_NAME = "chemistry"
ADAPTER_VERSION = "0.1.0"
SOURCE_FORMAT = "openenv"
STUDY_ROOT = Path(__file__).resolve().parents[2]
SEALED_SPLIT_NAMES = frozenset({"heldout", "heldout300", "held_out", "held-out"})
_HELDOUT_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9])held[_-]?out(?:300)?(?:$|[^a-z0-9])")
_MISSING = object()
_T = TypeVar("_T")


class SealedSplitError(ValueError):
    """Raised when code attempts to open or inspect a sealed held-out split."""


class ChemistrySourceError(ValueError):
    """Raised when pinned source metadata or checksums fail validation."""


def is_heldout_identifier(label_or_path: str | Path) -> bool:
    """Return True when a split name or path references sealed held-out tasks."""

    text = str(label_or_path).lower()
    return text in SEALED_SPLIT_NAMES or "heldout" in text or bool(_HELDOUT_TOKEN_RE.search(text))


def assert_not_heldout(label_or_path: str | Path) -> None:
    """Reject any path or split identifier touching sealed held-out tasks."""

    if is_heldout_identifier(label_or_path):
        raise SealedSplitError(f"refusing access to sealed held-out split: {label_or_path}")


def round_robin_select(
    buckets: Iterable[list[_T]],
    *,
    key_fn: Callable[[_T], str],
    limit: int,
) -> list[_T]:
    """Select up to `limit` unique items in deterministic round-robin order across buckets."""

    bucket_list = list(buckets)
    if limit <= 0 or not bucket_list:
        return []
    selected: list[_T] = []
    seen: set[str] = set()
    for row_slice in itertools.zip_longest(*bucket_list, fillvalue=_MISSING):
        for item in row_slice:
            if item is _MISSING:
                continue
            typed_item: _T = item  # type: ignore[assignment]
            item_key = key_fn(typed_item)
            if item_key in seen:
                continue
            seen.add(item_key)
            selected.append(typed_item)
            if len(selected) >= limit:
                return selected
    return selected


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest for an existing file."""

    assert_not_heldout(path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    """Load a non-heldout JSON object from disk."""

    assert_not_heldout(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ChemistrySourceError(f"expected a JSON object in {path}")
    return data


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write a formatted JSON object to disk."""

    assert_not_heldout(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a non-heldout JSONL file after checking the sealed-split guard."""

    assert_not_heldout(path)
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _check_single_file(curated_dir: Path, rel_path: str, expected: str) -> dict[str, Any]:
    target = curated_dir / rel_path
    if is_heldout_identifier(rel_path):
        return {
            "expected_sha256": expected,
            "status": "violation_present" if target.exists() else "sealed_not_downloaded",
            "verified_match": False,
        }
    if not target.is_file():
        return {"expected_sha256": expected, "status": "missing", "verified_match": False}
    observed = sha256_file(target)
    matched = observed == expected
    return {
        "expected_sha256": expected,
        "observed_sha256": observed,
        "size_bytes": target.stat().st_size,
        "status": "verified" if matched else "mismatch",
        "verified_match": matched,
    }


def verify_non_heldout_checksums(
    curated_dir: Path, checksums: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """Verify SHA-256 digests for downloaded non-heldout files in RetroEnv-Curated."""

    assert_not_heldout(curated_dir)
    return {
        rel_path: _check_single_file(curated_dir, rel_path, expected)
        for rel_path, expected in sorted(checksums.items())
    }


def _unverified_checksums(checksum_map: dict[str, str]) -> dict[str, dict[str, Any]]:
    return {
        rel: {
            "expected_sha256": digest,
            "status": "sealed_not_downloaded" if is_heldout_identifier(rel) else "pinned_only",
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
    curated_checksums: dict[str, Any],
    curated_dir: Path | None = None,
) -> dict[str, Any]:
    """Assemble the compact machine-readable source audit without opening heldout."""

    raw_map = curated_checksums.get("sha256", curated_checksums)
    if not isinstance(raw_map, dict):
        raise ChemistrySourceError("curated_checksums must map relative paths to SHA-256 digests")
    checksum_map = {str(k): str(v) for k, v in raw_map.items()}
    file_checks = (
        verify_non_heldout_checksums(curated_dir, checksum_map)
        if curated_dir is not None
        else _unverified_checksums(checksum_map)
    )
    heldout_entries = [v for k, v in file_checks.items() if is_heldout_identifier(k)]
    non_heldout_entries = [v for k, v in file_checks.items() if not is_heldout_identifier(k)]
    heldout_ok = bool(heldout_entries) and all(
        entry["status"] == "sealed_not_downloaded" for entry in heldout_entries
    )
    non_heldout_ok = (
        curated_dir is not None
        and bool(non_heldout_entries)
        and all(entry["verified_match"] for entry in non_heldout_entries)
    )
    return {
        "schema_version": "anarres.chemistry.source-audit.v1",
        "sources_count": len(sources_manifest.get("artifacts", [])),
        "heldout_accessed": False,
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
