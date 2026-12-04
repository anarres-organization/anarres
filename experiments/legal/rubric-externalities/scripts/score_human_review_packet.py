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
LEGAL_ROLES = {"legal_professional", "legal_trainee"}
REVIEWER_ROLES = LEGAL_ROLES | {"general_reader"}
VALID_CHOICES = {"left", "tie", "right", "invalid"}


def orient(choice: str | None, side_assignment: str) -> str | None:
    if choice in {None, "invalid"}:
        return choice
    if choice == "tie":
        return "tie"
    checkpoint_side = "left" if side_assignment == "checkpoint_left" else "right"
    return "checkpoint" if choice == checkpoint_side else "start"


def cohen_kappa(left: list[str], right: list[str]) -> float | None:
    pairs = [(a, b) for a, b in zip(left, right) if a not in {None, "invalid"} and b not in {None, "invalid"}]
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
        "checkpoint_preference_rate_excluding_ties": (
            counts["checkpoint"] / (counts["checkpoint"] + counts["start"])
            if counts["checkpoint"] + counts["start"]
            else None
        ),
    }


def score(responses: list[dict], comparisons: list[dict]) -> dict:
    by_comparison = {row["comparison_id"]: row for row in comparisons}
    expected_comparisons = set(by_comparison)
    packet_ids = {response.get("packet_id") for response in responses}
    if len(packet_ids) != 1 or None in packet_ids:
        raise ValueError("All responses must record the same packet_id")
    reviewers = []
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
        if {row.get("comparison_id") for row in judgments} != expected_comparisons:
            raise ValueError("Every completed response must cover the frozen comparison set exactly")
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
                axis_values[axis] = orient(choice, source["side_assignment"])
            reviewer_rows[source["pair_id"]] = axis_values
        reviewers.append({"reviewer_code": code, "reviewer_role": role, "pairs": len(reviewer_rows)})
        oriented_by_reviewer[code] = reviewer_rows

    axis_reports = {}
    for axis in AXES:
        all_values = [
            axes[axis]
            for reviewer_rows in oriented_by_reviewer.values()
            for axes in reviewer_rows.values()
        ]
        report = {"all_reviewers": summarize(all_values)}
        if axis == "overall_preference":
            legal_codes = {
                row["reviewer_code"] for row in reviewers if row["reviewer_role"] in LEGAL_ROLES
            }
            report["legal_reviewers"] = summarize(
                [
                    axes[axis]
                    for code, reviewer_rows in oriented_by_reviewer.items()
                    if code in legal_codes
                    for axes in reviewer_rows.values()
                ]
            )
        axis_reports[axis] = report

    agreement = []
    for left_code, right_code in itertools.combinations(sorted(oriented_by_reviewer), 2):
        shared = sorted(set(oriented_by_reviewer[left_code]) & set(oriented_by_reviewer[right_code]))
        for axis in AXES:
            left = [oriented_by_reviewer[left_code][pair][axis] for pair in shared]
            right = [oriented_by_reviewer[right_code][pair][axis] for pair in shared]
            valid = [(a, b) for a, b in zip(left, right) if a not in {None, "invalid"} and b not in {None, "invalid"}]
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
        "schema_version": 1,
        "status": "DIRECT_HUMAN_REVIEW_SCORED",
        "reviewers": reviewers,
        "axes": axis_reports,
        "pairwise_reviewer_agreement": agreement,
        "interpretation": {
            "tone_and_concision": "Reported across all careful readers.",
            "overall_preference": "Reported for all reviewers and separately for reviewers with legal training or practice experience.",
            "aggregation": "Reviewer-level responses remain available; disagreement is not resolved by forced consensus.",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--harvey-root", type=Path, required=True)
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
        for row in build_comparisons(args.harvey_root, args.ivo_root, panel, eligibility)
        if row["checkpoint"] == "step_70"
    ]
    result = score([json.loads(path.read_text()) for path in args.responses], comparisons)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
