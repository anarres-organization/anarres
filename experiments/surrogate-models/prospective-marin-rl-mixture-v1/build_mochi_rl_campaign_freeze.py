#!/usr/bin/env python3
"""Freeze a selective forecast for Marin's live Mochi RL data campaign."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CANDIDATES = ROOT / "MOCHI_RL_CAMPAIGN_CANDIDATES.json"
CUTOFF = ROOT / "MOCHI_RL_CAMPAIGN_CUTOFF_V2.json"
OUTPUT = ROOT / "MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE_V2.json"


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected object in {path}")
    return value


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jaccard(left: set[str], right: set[str]) -> float:
    return len(left & right) / len(left | right)


def overlap_prediction(candidate: dict[str, Any], training: list[dict[str, Any]]) -> float:
    candidate_sources = set(candidate["sources"])
    weighted: list[tuple[float, float]] = []
    for row in training:
        similarity = jaccard(candidate_sources, set(row["sources"]))
        if similarity > 0:
            weighted.append((similarity, row["delta_vs_published_reference"]))
    if not weighted:
        return sum(row["delta_vs_published_reference"] for row in training) / len(training)
    return sum(weight * value for weight, value in weighted) / sum(weight for weight, _ in weighted)


def audit_overlap_baseline(
    candidates: dict[str, dict[str, Any]], observed: list[dict[str, Any]]
) -> dict[str, Any]:
    rows = [{**row, "sources": candidates[row["candidate_id"]]["sources"]} for row in observed]
    predictions: dict[str, float] = {}
    for index, row in enumerate(rows):
        predictions[row["candidate_id"]] = overlap_prediction(row, rows[:index] + rows[index + 1 :])
    absolute_errors = [
        abs(predictions[row["candidate_id"]] - row["delta_vs_published_reference"]) for row in rows
    ]
    correct = 0
    total = 0
    for left_index, left in enumerate(rows):
        for right in rows[left_index + 1 :]:
            pair_training = [
                row
                for row in rows
                if row["candidate_id"] not in {left["candidate_id"], right["candidate_id"]}
            ]
            predicted_difference = overlap_prediction(left, pair_training) - overlap_prediction(
                right, pair_training
            )
            observed_difference = (
                left["delta_vs_published_reference"] - right["delta_vs_published_reference"]
            )
            correct += predicted_difference * observed_difference > 0
            total += 1
    return {
        "name": "source_overlap_complete_candidate_holdouts",
        "evaluation": {
            "absolute_error": "leave one complete candidate out",
            "pairwise_ordering": "leave both compared candidates out",
        },
        "candidate_count": len(rows),
        "mean_absolute_error_pp": 100 * sum(absolute_errors) / len(absolute_errors),
        "pairwise_ordering_accuracy": correct / total,
        "advancement_gate": {
            "required_pairwise_ordering_accuracy": 0.5,
            "passed": correct / total > 0.5,
        },
        "conclusion": (
            "Static source overlap does not support candidate-specific ranking. "
            "Do not use it to allocate another training run."
        ),
    }


def build() -> dict[str, Any]:
    candidate_artifact = read_object(CANDIDATES)
    cutoff = read_object(CUTOFF)
    candidates = {row["candidate_id"]: row for row in candidate_artifact["candidates"]}
    observed = cutoff["observed_outcomes"]
    observed_ids = {row["candidate_id"] for row in observed}
    if not observed_ids <= candidates.keys():
        raise ValueError("cutoff contains an unknown candidate")

    overlap_audit = audit_overlap_baseline(candidates, observed)
    if overlap_audit["advancement_gate"]["passed"]:
        raise ValueError("the selective freeze assumes the overlap baseline fails")

    deltas = [row["delta_vs_published_reference"] for row in observed]
    unopened = sorted(set(candidates) - observed_ids)
    incumbent = max(observed, key=lambda row: row["micro210_score"])
    positive = sum(delta > 0 for delta in deltas)

    return {
        "artifact": "anarres_mochi_rl_data_campaign_prospective_freeze_v2",
        "supersedes": "MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE.json",
        "correction": cutoff["correction"],
        "evidence_class": "prospective_selective_prediction",
        "information_cutoff": cutoff["information_cutoff"],
        "input_digests": {
            "candidates_sha256": digest(CANDIDATES),
            "cutoff_sha256": digest(CUTOFF),
        },
        "question": (
            "Can public candidate metadata and the completed campaign results available at "
            "the cutoff support choosing an unopened Mochi RL data mixture?"
        ),
        "development_evidence": {
            "completed_candidate_count": len(observed),
            "positive_delta_count": positive,
            "positive_delta_rate": positive / len(observed),
            "mean_delta_vs_reference_pp": 100 * sum(deltas) / len(deltas),
            "observed_delta_vs_reference_range_pp": [100 * min(deltas), 100 * max(deltas)],
            "best_observed_candidate": incumbent["candidate_id"],
            "best_observed_delta_vs_reference_pp": 100 * incumbent["delta_vs_published_reference"],
            "matched_initializer_delta_available": False,
        },
        "candidate_conditioned_baseline_audit": overlap_audit,
        "prediction_targets": {
            "candidate_ids": unopened,
            "count": len(unopened),
            "outcomes_opened_at_freeze": False,
        },
        "prediction": {
            "candidate_specific_ordering": "abstain",
            "candidate_specific_regression": "abstain",
            "shared_reference_prediction": {
                "expected_micro210_delta_vs_reference_pp": 100 * sum(deltas) / len(deltas),
                "empirical_development_delta_vs_reference_range_pp": [
                    100 * min(deltas),
                    100 * max(deltas),
                ],
                "boundary": (
                    "This is a campaign base-rate reference against SFT step-400407, not a "
                    "matched initializer delta, calibrated interval, or candidate-specific "
                    "forecast."
                ),
            },
            "decision": "retain_best_observed_candidate",
            "selected_candidate": incumbent["candidate_id"],
            "reason": (
                "The only candidate-conditioned public baseline performs below chance on "
                "leave-one-candidate-out ordering, and no source-stratified starting-policy "
                "measurements are available for the unopened mixtures."
            ),
        },
        "required_to_open_candidate_specific_predictions": [
            (
                "a content-addressed identity and matched Micro210 evaluation for the V5 SFT "
                "step-2100 initializer"
            ),
            "source-stratified starting-policy success and mixed-outcome measurements",
            "generated-token cost and infrastructure-valid coverage by source",
            "target affinity and protected-capability coverage by source",
            (
                "a candidate-conditioned rule that beats the campaign base rate and "
                "source-overlap baseline under complete-candidate holdouts"
            ),
        ],
        "future_scoring": [
            "base-rate absolute error as each frozen target opens",
            "regret of retaining the incumbent versus each newly completed candidate",
            "coverage and selective regret of the abstention decision",
            "candidate-specific ordering only after the measurement gate opens",
        ],
        "claim_boundary": (
            "This freeze is timestamped before the listed target outcomes are opened. It "
            "establishes a prospective abstention and base-rate reference, not a successful "
            "candidate-ranking model. Post-cutoff outcomes cannot change this artifact."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    encoded = json.dumps(build(), indent=2, sort_keys=True) + "\n"
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != encoded:
            raise SystemExit(f"stale artifact: {OUTPUT}")
        return
    OUTPUT.write_text(encoded, encoding="utf-8")


if __name__ == "__main__":
    main()
