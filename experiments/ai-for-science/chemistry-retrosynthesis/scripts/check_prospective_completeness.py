#!/usr/bin/env python3
"""Verify prospective run-matrix completeness before opening the sealed heldout split."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

STUDY_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROTOCOL = STUDY_ROOT / "PROSPECTIVE_STUDY_PROTOCOL.json"
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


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


def _validate_receipt(
    rec: dict[str, Any],
    key: tuple[str, float, int],
    expected_digest: str,
    max_infra: float,
    min_tokens: int,
    budget_tokens: int,
    max_hours: float,
) -> list[str]:
    errs: list[str] = []
    if rec.get("protocol_sha256") != expected_digest:
        errs.append(f"{key}: protocol_sha256 mismatch")
    if rec.get("status") != "complete":
        errs.append(f"{key}: status is {rec.get('status')!r}, expected 'complete'")
    if "heldout_accessed" not in rec or not isinstance(rec["heldout_accessed"], bool):
        errs.append(f"{key}: heldout_accessed must be an explicit boolean")
    elif rec["heldout_accessed"]:
        errs.append(f"{key}: heldout_accessed must be false during training/selection")

    infra = rec.get("infrastructure_failure_rate")
    if not isinstance(infra, (int, float)) or isinstance(infra, bool) or not math.isfinite(infra):
        errs.append(f"{key}: infrastructure_failure_rate must be a finite float")
    elif infra < 0.0 or infra > max_infra:
        errs.append(f"{key}: infrastructure_failure_rate {infra} outside [0.0, {max_infra}]")

    tokens = rec.get("generated_action_tokens")
    if not isinstance(tokens, int) or isinstance(tokens, bool):
        errs.append(f"{key}: generated_action_tokens must be an explicit integer")
    elif tokens < min_tokens or tokens > budget_tokens:
        errs.append(
            f"{key}: generated_action_tokens {tokens} outside [{min_tokens}, {budget_tokens}]"
        )

    hours = rec.get("wall_clock_hours")
    if not isinstance(hours, (int, float)) or isinstance(hours, bool) or not math.isfinite(hours):
        errs.append(f"{key}: wall_clock_hours must be a finite positive float")
    elif hours <= 0.0 or hours > max_hours:
        errs.append(f"{key}: wall_clock_hours {hours} outside (0.0, {max_hours}]")

    ckpt = rec.get("selected_checkpoint_id")
    if not isinstance(ckpt, str) or not ckpt.strip():
        errs.append(f"{key}: selected_checkpoint_id must be a non-empty string")

    val_sha = rec.get("validation_selection_sha256")
    if not isinstance(val_sha, str) or not HEX64_RE.match(val_sha):
        errs.append(f"{key}: validation_selection_sha256 must be a 64-char lowercase hex SHA-256")

    return errs


def evaluate_completeness(
    protocol_path: Path,
    receipts: list[dict[str, Any]],
) -> dict[str, Any]:
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    expected_digest = protocol_sha256(protocol_path)
    expected = expected_run_keys(protocol)
    gate = protocol["completeness_gate"]
    max_infra = float(gate["max_infrastructure_failure_rate"])
    budget = protocol["run_matrix"]["matched_compute_budget"]
    budget_tokens = int(budget["generated_action_tokens_per_run"])
    min_tokens = int(round(float(gate.get("min_budget_completion_fraction", 0.95)) * budget_tokens))
    max_hours = float(budget["max_wall_clock_hours_per_run"])

    seen: set[tuple[str, float, int]] = set()
    valid_runs = 0
    errors: list[str] = []

    for idx, rec in enumerate(receipts):
        if not isinstance(rec, dict):
            errors.append(f"receipt[{idx}] is not a JSON object")
            continue
        cand = rec.get("candidate")
        beta = rec.get("kl_beta")
        seed = rec.get("seed")
        if (
            not isinstance(cand, str)
            or not isinstance(beta, (int, float))
            or isinstance(beta, bool)
            or not isinstance(seed, int)
            or isinstance(seed, bool)
        ):
            errors.append(f"receipt[{idx}] missing or malformed run key fields")
            continue
        key = (cand, float(beta), seed)
        if key not in expected:
            errors.append(f"receipt[{idx}] unexpected run key {key}")
            continue
        if key in seen:
            errors.append(f"receipt[{idx}] duplicate run key {key}")
            continue
        seen.add(key)
        rec_errors = _validate_receipt(
            rec, key, expected_digest, max_infra, min_tokens, budget_tokens, max_hours
        )
        if rec_errors:
            errors.extend(rec_errors)
        else:
            valid_runs += 1

    missing = sorted(expected - seen)
    if missing:
        errors.append(f"missing {len(missing)} required run receipts")

    return {
        "heldout_unlocked": len(errors) == 0 and valid_runs == len(expected),
        "protocol_sha256": expected_digest,
        "required_runs": len(expected),
        "valid_runs": valid_runs,
        "missing_runs": [list(k) for k in missing],
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument(
        "--receipts",
        type=Path,
        required=True,
        help="JSONL file of prospective run receipts.",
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
