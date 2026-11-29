"""Source provenance, SHA-256 checks, and sealed-split guards for RetroEnv."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import stat
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, TypeVar

ADAPTER_NAME = "chemistry"
ADAPTER_VERSION = "0.1.0"
DOMAIN_NAME = "chemistry-retrosynthesis"
SOURCE_FORMAT = "openenv"
MEASUREMENT_CONTRACT_ID = "retroenv-curated-train-pool-v1"
CURATED_DATASET_URI = "https://huggingface.co/datasets/LiteFold/RetroEnv-Curated"
CURATED_LICENSE = "CC-BY-4.0"
STUDY_ROOT = Path(__file__).resolve().parents[2]
MUTABLE_REVISIONS = frozenset({"latest", "main", "master", "head"})
_HELDOUT_TOKEN_RE = re.compile(r"(?:^|[^a-z])held[\s_-]?out")
_MISSING = object()
_T = TypeVar("_T")


class SealedSplitError(ValueError):
    """Raised when code attempts to open or inspect a sealed held-out split."""


class ChemistrySourceError(ValueError):
    """Raised when pinned source metadata or checksums fail validation."""


def reject_mutable_revision(revision: str) -> None:
    """Reject empty or mutable revision aliases such as latest, main, master, or HEAD."""

    cleaned = revision.strip()
    parts = cleaned.split(":")
    leaf = re.split(r"[:/]", cleaned.lower())[-1] if cleaned else ""
    if not cleaned or any(not part for part in parts) or leaf in MUTABLE_REVISIONS:
        raise ChemistrySourceError(f"mutable or empty source revision is not permitted: {revision}")


def is_heldout_identifier(label_or_path: str | Path) -> bool:
    """Return True when a split name or path references sealed held-out tasks."""

    return bool(_HELDOUT_TOKEN_RE.search(str(label_or_path).lower()))


def _symlink_target(path: Path) -> Path | None:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ChemistrySourceError(f"cannot inspect source path: {path}") from error
    if not stat.S_ISLNK(mode):
        return None
    try:
        target = path.readlink()
    except OSError as error:
        raise ChemistrySourceError(f"cannot inspect source symlink: {path}") from error
    return target if target.is_absolute() else path.parent / target


def _has_heldout_symlink(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError) as error:
        raise ChemistrySourceError(f"cannot resolve source path: {path}") from error
    pending = [path.absolute(), resolved]
    visited: set[Path] = set()
    while pending:
        candidate = pending.pop()
        if candidate in visited:
            continue
        visited.add(candidate)
        if is_heldout_identifier(candidate):
            return True
        targets = (_symlink_target(part) for part in (candidate, *candidate.parents))
        pending.extend(target for target in targets if target is not None)
    return False


def assert_not_heldout(label_or_path: str | Path) -> None:
    """Reject any path or split identifier touching sealed held-out tasks."""

    if is_heldout_identifier(label_or_path) or _has_heldout_symlink(Path(label_or_path)):
        raise SealedSplitError(f"refusing access to sealed held-out split: {label_or_path}")


def _claim_unvisited_dir(path: Path, visited: set[tuple[int, int]]) -> bool:
    try:
        stat = path.stat()
    except OSError as error:
        raise ChemistrySourceError(f"cannot inspect source directory: {path}") from error
    key = (stat.st_dev, stat.st_ino)
    if key in visited:
        return False
    visited.add(key)
    return True


def _iter_directory_entries(directory: Path) -> Iterable[Path]:
    visited: set[tuple[int, int]] = set()
    _claim_unvisited_dir(directory, visited)
    errors: list[OSError] = []
    for root_str, dirnames, filenames in os.walk(
        directory, followlinks=True, onerror=errors.append
    ):
        root = Path(root_str)
        for name in (*dirnames, *filenames):
            yield root / name
        dirnames[:] = [d for d in dirnames if _claim_unvisited_dir(root / d, visited)]
    if errors:
        raise ChemistrySourceError(f"cannot inspect source directory: {directory}") from errors[0]


def _find_heldout_in_directory(directory: Path | None) -> Path | None:
    if directory is None or not directory.is_dir():
        return None
    for child in _iter_directory_entries(directory):
        if is_heldout_identifier(child.relative_to(directory)) or _has_heldout_symlink(child):
            return child
    return None


def assert_directory_excludes_heldout(directory: Path) -> None:
    """Reject a directory path or any descendant referencing sealed held-out tasks."""

    assert_not_heldout(directory)
    if (found := _find_heldout_in_directory(directory)) is not None:
        raise SealedSplitError(f"sealed heldout file present in directory: {found}")


def task_difficulty_tier(difficulty: Any) -> str:
    """Extract normalized task difficulty tier from a task difficulty mapping."""

    if isinstance(difficulty, Mapping):
        return str(difficulty.get("tier", "unknown"))
    return "unknown"


def count_tiers_and_variants(
    tasks: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, int], dict[str, int]]:
    """Return sorted difficulty-tier and constraint-variant counts for task records."""

    tiers: Counter[str] = Counter()
    variants: Counter[str] = Counter()
    for row in tasks:
        tiers[task_difficulty_tier(row.get("difficulty"))] += 1
        variants[str(row.get("variant", "standard"))] += 1
    return dict(sorted(tiers.items())), dict(sorted(variants.items()))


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
    stream = itertools.chain.from_iterable(itertools.zip_longest(*bucket_list, fillvalue=_MISSING))
    for item in stream:
        if item is _MISSING:
            continue
        typed_item: _T = item  # type: ignore[assignment]
        item_key = key_fn(typed_item)
        if item_key in seen:
            continue
        seen.add(item_key)
        selected.append(typed_item)
        if len(selected) >= limit:
            break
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


def _checksum_target(curated_dir: Path, rel_path: str) -> Path:
    relative = Path(rel_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ChemistrySourceError(f"checksum path must stay within curated directory: {rel_path}")
    target = curated_dir / rel_path
    try:
        contained = target.resolve().is_relative_to(curated_dir.resolve())
    except (OSError, RuntimeError) as error:
        raise ChemistrySourceError(f"cannot resolve checksum path: {rel_path}") from error
    if not contained:
        raise ChemistrySourceError(f"checksum path escapes curated directory: {rel_path}")
    return target


def _check_single_file(curated_dir: Path, rel_path: str, expected: str) -> dict[str, Any]:
    target = _checksum_target(curated_dir, rel_path)
    if is_heldout_identifier(rel_path):
        present = target.exists() or target.is_symlink()
        return {
            "expected_sha256": expected,
            "status": "violation_present" if present else "sealed_not_downloaded",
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


def _parse_checksum_map(curated_checksums: dict[str, Any]) -> dict[str, str]:
    raw_map = curated_checksums.get("sha256", curated_checksums)
    if not isinstance(raw_map, dict):
        raise ChemistrySourceError("curated_checksums must map relative paths to SHA-256 digests")
    return {str(k): str(v) for k, v in raw_map.items()}


def _all_regular_verified(file_checks: dict[str, dict[str, Any]]) -> bool:
    regular = [
        bool(v["verified_match"]) for k, v in file_checks.items() if not is_heldout_identifier(k)
    ]
    return bool(regular) and all(regular)


def _summarize_file_checks(
    file_checks: dict[str, dict[str, Any]], curated_dir: Path | None
) -> tuple[bool, bool]:
    if curated_dir is None or not curated_dir.is_dir():
        return False, False
    sealed = {v["status"] for k, v in file_checks.items() if is_heldout_identifier(k)}
    heldout_ok = (
        sealed == {"sealed_not_downloaded"} and _find_heldout_in_directory(curated_dir) is None
    )
    regular_ok = curated_dir is not None and _all_regular_verified(file_checks)
    return heldout_ok, regular_ok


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

    checksum_map = _parse_checksum_map(curated_checksums)
    file_checks = (
        verify_non_heldout_checksums(curated_dir, checksum_map)
        if curated_dir is not None
        else _unverified_checksums(checksum_map)
    )
    heldout_ok, non_heldout_ok = _summarize_file_checks(file_checks, curated_dir)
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
