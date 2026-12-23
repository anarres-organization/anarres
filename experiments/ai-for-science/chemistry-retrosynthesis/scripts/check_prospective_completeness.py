#!/usr/bin/env python3
"""Verify prospective run-matrix completeness before opening the sealed heldout split."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

STUDY_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROTOCOL = STUDY_ROOT / "PROSPECTIVE_STUDY_PROTOCOL.json"


def protocol_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_run_keys(protocol: dict[str, Any]) -> set[tuple[str, float, int]]:
    matrix = protocol["run_matrix"]
    return {
        (str(cand), float(beta), int(seed))
        for cand in matrix["candidates"]
        for beta in matrix["kl_betas"]
        for seed in matrix["paired_seeds"]
    }


def evaluate_completeness(
    protocol_path: Path,
    receipts: list[dict[str, Any]],
) -> dict[str, Any]:
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    expected_digest = protocol_sha256(protocol_path)
    expected = expected_run_keys(protocol)
    gate = protocol["completeness_gate"]
    max_infra = float(gate["max_infrastructure_failure_rate"])
    budget_tokens = int(
        protocol["run_matrix"]["matched_compute_budget"]["generated_action_tokens_per_run"]
    )

    seen: set[tuple[str, float, int]] = set()
    errors: list[str] = []

    for idx, rec in enumerate(receipts):
        key = (str(rec.get("candidate")), float(rec.get("kl_beta", -1.0)), int(rec.get("seed", -1)))
        if key not in expected:
            errors.append(f"receipt[{idx}] unexpected run key {key}")
            continue
        if key in seen:
            errors.append(f"receipt[{idx}] duplicate run key {key}")
            continue
        seen.add(key)
        if rec.get("protocol_sha256") != expected_digest:
            errors.append(f"{key}: protocol_sha256 mismatch")
        if rec.get("status") != "complete":
            errors.append(f"{key}: status is {rec.get('status')!r}, expected 'complete'")
        if bool(rec.get("heldout_accessed", False)):
            errors.append(f"{key}: heldout_accessed must be false during training/selection")
        if float(rec.get("infrastructure_failure_rate", 1.0)) > max_infra:
            errors.append(f"{key}: infrastructure_failure_rate exceeds {max_infra}")
        if int(rec.get("generated_action_tokens", 0)) > budget_tokens:
            errors.append(f"{key}: generated_action_tokens exceeds budget {budget_tokens}")

    missing = sorted(expected - seen)
    if missing:
        errors.append(f"missing {len(missing)} required run receipts")

    return {
        "heldout_unlocked": len(errors) == 0 and len(seen) == len(expected),
        "protocol_sha256": expected_digest,
        "required_runs": len(expected),
        "valid_runs": len(seen) if not errors else len(seen),
        "missing_runs": [list(k) for k in missing],
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument(
        "--receipts", type=Path, required=True, help="JSONL file of prospective run receipts."
    )
    args = parser.parse_args()
    receipts = [
        json.loads(line)
        for line in args.receipts.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    report = evaluate_completeness(args.protocol, receipts)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["heldout_unlocked"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
