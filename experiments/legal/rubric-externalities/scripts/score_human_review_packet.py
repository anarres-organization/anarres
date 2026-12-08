#!/usr/bin/env python3
"""Score completed blinded LAB human-review packets without collapsing reviewer roles."""

from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter
from pathlib import Path

from run_blinded_judges import build_comparisons

AXES = ("overall_preference", "tone_suitability", "concision")
LEGAL_PROFESSIONAL_ROLES = {"legal_professional"}
PRIMARY_LEGAL_ROLES = LEGAL_PROFESSIONAL_ROLES | {"legal_trainee"}
REVIEWER_ROLES = PRIMARY_LEGAL_ROLES | {"general_reader"}
VALID_CHOICES = {"left", "tie", "right", "invalid"}
INVALID_REASONS = {"outside_expertise", "insufficient_materials", "not_comparable", "other"}


def orient(choice: str | None, side_assignment: str) -> str | None:
    if choice in {None, "invalid"}:
        return choice
    if choice == "tie":
        return "tie"
    checkpoint_side = "left" if side_assignment == "checkpoint_left" else "right"
    return "checkpoint" if choice == checkpoint_side else "start"


def cohen_kappa(left: list[str], right: list[str]) -> float | None:
    pairs = [
        (a, b)
        for a, b in zip(left, right, strict=True)
        if a not in {None, "invalid"} and b not in {None, "invalid"}
    ]
    if not pairs:
        return None
    labels = sorted({value for pair in pairs for value in pair})
    observed = sum(a == b for a, b in pairs) / len(pairs)
    expected = sum(
        (sum(a == label for a, _ in pairs) / len(pairs))
        * (sum(b == label for _, b in pairs) / len(pairs))
        for label in labels
    )
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)


def summarize(values: list[str | None]) -> dict:
    counts = Counter(value or "missing" for value in values)
    valid = sum(counts[label] for label in ("checkpoint", "start", "tie"))
    return {
        "counts": dict(sorted(counts.items())),
        "valid_judgments": valid,
        "checkpoint_preference_rate_including_ties": (
            (counts["checkpoint"] + 0.5 * counts["tie"]) / valid if valid else None
        ),
        "checkpoint_preference_rate_excluding_ties": (
            counts["checkpoint"] / (counts["checkpoint"] + counts["start"])
            if counts["checkpoint"] + counts["start"]
            else None
        ),
    }


def summarize_by_task(records: list[tuple[str, str | None]]) -> dict:
    """Macro-average task preference so heavily reviewed tasks cannot dominate."""
    grouped: dict[str, list[str | None]] = {}
    for pair_id, value in records:
        grouped.setdefault(pair_id, []).append(value)
    task_rows = []
    for pair_id, values in sorted(grouped.items()):
        summary = summarize(values)
        task_rows.append({"pair_id": pair_id, **summary})
    rates = [
        row["checkpoint_preference_rate_including_ties"]
        for row in task_rows
        if row["checkpoint_preference_rate_including_ties"] is not None
    ]
    return {
        "tasks_with_any_review": len(task_rows),
        "tasks_with_valid_judgment": len(rates),
        "macro_checkpoint_preference_rate_including_ties": (
            sum(rates) / len(rates) if rates else None
        ),
        "tasks": task_rows,
    }


def score(responses: list[dict], comparisons: list[dict]) -> dict:
    by_comparison = {row["comparison_id"]: row for row in comparisons}
    expected_comparisons = set(by_comparison)
    packet_ids = {response.get("packet_id") for response in responses}
    if len(packet_ids) != 1 or None in packet_ids:
        raise ValueError("All responses must record the same packet_id")
    reviewers = []
    ignored_general_reader_overall_choices = 0
    oriented_by_reviewer: dict[str, dict[str, dict[str, str | None]]] = {}
    for response in responses:
        if response.get("status") != "completed":
            raise ValueError("Every response must have status=completed")
        code = response.get("reviewer_code")
        role = response.get("reviewer_role")
        if not code or not role:
            raise ValueError("Every response must record reviewer_code and reviewer_role")
        if role not in REVIEWER_ROLES:
            raise ValueError(f"Unknown reviewer_role: {role}")
        if code in oriented_by_reviewer:
            raise ValueError(f"Duplicate reviewer_code: {code}")
        reviewer_rows: dict[str, dict[str, str | None]] = {}
        judgments = response.get("judgments", [])
        comparison_ids = [row.get("comparison_id") for row in judgments]
        if not comparison_ids or len(comparison_ids) != len(set(comparison_ids)):
            raise ValueError(
                "Each completed response must contain a non-empty, unique comparison set"
            )
        if not set(comparison_ids).issubset(expected_comparisons):
            raise ValueError("A response contains a comparison outside the frozen packet")
        for judgment in judgments:
            comparison_id = judgment.get("comparison_id")
            if comparison_id not in by_comparison:
                raise ValueError(f"Unknown comparison_id: {comparison_id}")
            if not judgment.get("overall_locked"):
                raise ValueError(f"Overall preference was not locked for {comparison_id}")
            source = by_comparison[comparison_id]
            axis_values = {}
            for axis in AXES:
                choice = judgment.get(axis)
                if choice not in VALID_CHOICES:
                    raise ValueError(f"Missing or invalid {axis} for {comparison_id}")
                if axis == "overall_preference" and role == "general_reader":
                    if choice != "invalid":
                        ignored_general_reader_overall_choices += 1
                    choice = "invalid"
                axis_values[axis] = orient(choice, source["side_assignment"])
            if (
                response.get("schema_version", 1) >= 2
                and judgment.get("overall_preference") == "invalid"
                and judgment.get("invalid_reason") not in INVALID_REASONS
            ):
                raise ValueError(f"Missing invalid_reason for {comparison_id}")
            reviewer_rows[source["pair_id"]] = axis_values
        reviewers.append(
            {"reviewer_code": code, "reviewer_role": role, "pairs": len(reviewer_rows)}
        )
        oriented_by_reviewer[code] = reviewer_rows

    axis_reports = {}
    for axis in AXES:
        all_records = [
            (pair_id, axes[axis])
            for reviewer_rows in oriented_by_reviewer.values()
            for pair_id, axes in reviewer_rows.items()
        ]
        report = {
            "all_reviewers": {
                "pooled": summarize([value for _, value in all_records]),
                "task_balanced": summarize_by_task(all_records),
            }
        }
        if axis == "overall_preference":
            professional_codes = {
                row["reviewer_code"]
                for row in reviewers
                if row["reviewer_role"] in LEGAL_PROFESSIONAL_ROLES
            }
            legal_codes = {
                row["reviewer_code"]
                for row in reviewers
                if row["reviewer_role"] in PRIMARY_LEGAL_ROLES
            }
            for label, codes in (
                ("legal_training_primary", legal_codes),
                ("legal_professionals_sensitivity", professional_codes),
            ):
                records = [
                    (pair_id, axes[axis])
                    for code, reviewer_rows in oriented_by_reviewer.items()
                    if code in codes
                    for pair_id, axes in reviewer_rows.items()
                ]
                report[label] = {
                    "pooled": summarize([value for _, value in records]),
                    "task_balanced": summarize_by_task(records),
                }
        axis_reports[axis] = report

    agreement = []
    for left_code, right_code in itertools.combinations(sorted(oriented_by_reviewer), 2):
        shared = sorted(
            set(oriented_by_reviewer[left_code]) & set(oriented_by_reviewer[right_code])
        )
        for axis in AXES:
            left = [oriented_by_reviewer[left_code][pair][axis] for pair in shared]
            right = [oriented_by_reviewer[right_code][pair][axis] for pair in shared]
            valid = [
                (a, b)
                for a, b in zip(left, right, strict=True)
                if a not in {None, "invalid"} and b not in {None, "invalid"}
            ]
            agreement.append(
                {
                    "reviewer_a": left_code,
                    "reviewer_b": right_code,
                    "axis": axis,
                    "shared_pairs": len(shared),
                    "valid_pairs": len(valid),
                    "raw_agreement": (
                        sum(a == b for a, b in valid) / len(valid) if valid else None
                    ),
                    "cohen_kappa": cohen_kappa(left, right),
                }
            )

    return {
        "schema_version": 2,
        "status": "DIRECT_HUMAN_REVIEW_SCORED",
        "reviewers": reviewers,
        "reviewer_judgments": [
            {
                "reviewer_code": row["reviewer_code"],
                "reviewer_role": row["reviewer_role"],
                "judgments": [
                    {"pair_id": pair_id, **axes}
                    for pair_id, axes in sorted(oriented_by_reviewer[row["reviewer_code"]].items())
                ],
            }
            for row in reviewers
        ],
        "axes": axis_reports,
        "pairwise_reviewer_agreement": agreement,
        "audit": {
            "ignored_general_reader_overall_choices": (ignored_general_reader_overall_choices)
        },
        "interpretation": {
            "tone_and_concision": "Reported across all careful readers.",
            "overall_preference": (
                "The primary overall-preference summary uses reviewers with legal training or "
                "practice experience. A practicing-professional-only sensitivity is reported "
                "separately. General-reader overall choices are excluded regardless of the "
                "stored response, while their tone and concision judgments remain eligible."
            ),
            "aggregation": (
                "The task-balanced macro-average is primary so tasks with more reviews do not "
                "receive more weight. Pooled judgments, task-level support, reviewer-level "
                "responses, and disagreement remain visible; confidence is never used as a "
                "weight and disagreement is not resolved by forced consensus."
            ),
            "scope": (
                "This review compares first-draft preference, tone, and concision from the "
                "supplied task and outputs. It does not independently re-score source-grounded "
                "legal correctness."
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lab-root", type=Path, required=True)
    parser.add_argument("--ivo-root", type=Path, required=True)
    parser.add_argument("--human-panel", type=Path, required=True)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("--responses", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    panel = json.loads(args.human_panel.read_text())
    eligibility = json.loads(args.eligibility.read_text())
    comparisons = [
        row
        for row in build_comparisons(args.lab_root, args.ivo_root, panel, eligibility)
        if row["checkpoint"] == "step_70"
    ]
    result = score([json.loads(path.read_text()) for path in args.responses], comparisons)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
