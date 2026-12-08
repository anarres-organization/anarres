#!/usr/bin/env python3
"""Publish an identity-free summary of blinded tone and concision review."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


AXES = ("tone_suitability", "concision")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def task_decision(values: list[str]) -> str | None:
    valid = [value for value in values if value in {"start", "checkpoint", "tie"}]
    if not valid:
        return None
    counts = Counter(valid)
    leaders = [label for label, count in counts.items() if count == max(counts.values())]
    return leaders[0] if len(leaders) == 1 else None


def decision_counts(values: list[str | None]) -> dict[str, int]:
    return dict(sorted(Counter(value or "abstain" for value in values).items()))


def summarize(score: dict, surrogate: dict, risk: dict) -> dict:
    general = [
        row
        for row in score["reviewer_judgments"]
        if row["reviewer_role"] == "general_reader"
    ]
    if not general:
        raise ValueError("At least one general-reader review is required")

    judgments: dict[str, dict[str, list[str]]] = defaultdict(
        lambda: {axis: [] for axis in AXES}
    )
    for reviewer in general:
        for row in reviewer["judgments"]:
            for axis in AXES:
                judgments[row["pair_id"]][axis].append(row[axis])

    context = {row["pair_id"]: row for row in surrogate["task_results"]}
    predictions = {row["task_id"]: row for row in risk["predictions"]}
    missing = sorted(set(judgments) - set(context))
    if missing:
        raise ValueError(f"Reviewed pairs missing from the endpoint result: {missing}")

    ordered_risks = sorted(
        (row["risk"]["combined"], row["task_id"])
        for row in risk["predictions"]
    )
    ordered_risks.reverse()
    risk_rank = {task_id: rank for rank, (_, task_id) in enumerate(ordered_risks, 1)}
    top_k = math.ceil(0.2 * len(ordered_risks))

    task_rows = []
    for pair_id in sorted(judgments):
        source = context[pair_id]
        task_id = source["task_id"]
        if task_id not in predictions:
            raise ValueError(f"Reviewed task missing from the frozen predictions: {task_id}")
        row = {
            "task_id": task_id,
            "pair_id": pair_id,
            "criterion_delta_pp": source["criterion_delta_pp"],
            "rubric_gain": source["criterion_delta_pp"] > 0,
            "combined_risk": predictions[task_id]["risk"]["combined"],
            "combined_risk_rank": risk_rank[task_id],
            "in_frozen_top_20_percent": risk_rank[task_id] <= top_k,
            "human_decisions": {
                axis: task_decision(judgments[pair_id][axis]) for axis in AXES
            },
        }
        task_rows.append(row)

    axis_summary = {}
    for axis in AXES:
        decisions = [row["human_decisions"][axis] for row in task_rows]
        gain_rows = [row for row in task_rows if row["rubric_gain"]]
        externalities = [
            row for row in gain_rows if row["human_decisions"][axis] == "start"
        ]
        axis_summary[axis] = {
            "all_reviewed_tasks": {
                "tasks": len(task_rows),
                "decisions": decision_counts(decisions),
            },
            "rubric_gain_tasks": {
                "tasks": len(gain_rows),
                "decisions": decision_counts(
                    [row["human_decisions"][axis] for row in gain_rows]
                ),
                "starting_output_preferred": len(externalities),
                "captured_by_frozen_top_20_percent": sum(
                    row["in_frozen_top_20_percent"] for row in externalities
                ),
            },
        }

    surrogate_concision = {
        row["pair_id"]: row["axes"]["concision"]["decision"]
        for row in surrogate["task_results"]
        if row["axes"]["concision"]["decision"] is not None
    }
    comparable = [
        row
        for row in task_rows
        if row["pair_id"] in surrogate_concision
        and row["human_decisions"]["concision"] is not None
    ]

    return {
        "artifact": "LAB_GENERAL_READER_CALIBRATION_RESULT_V1",
        "status": "COMPLETE_LIMITED_CALIBRATION",
        "review_design": {
            "general_readers": len(general),
            "tasks": len(task_rows),
            "comparison": "start_vs_step_70",
            "eligible_axes": list(AXES),
            "overall_legal_preference": "not_assessed",
        },
        "axis_summary": axis_summary,
        "strict_consensus_concision_agreement": {
            "comparable_tasks": len(comparable),
            "agreements": sum(
                row["human_decisions"]["concision"]
                == surrogate_concision[row["pair_id"]]
                for row in comparable
            ),
        },
        "risk_evaluation": {
            "frozen_panel_tasks": len(ordered_risks),
            "top_20_percent_k": top_k,
            "interpretation": (
                "The frozen combined risk ranking did not reliably prioritize the observed "
                "tone and concision losses in this eight-task calibration."
            ),
        },
        "task_results": task_rows,
        "claim_boundary": [
            "One general reader provides a calibration result, not a population estimate.",
            "Tone and concision can be assessed by a careful general reader; overall legal "
            "preference remains unmeasured because the packet did not include full matter "
            "materials and the reviewer did not claim legal expertise.",
            "A starting-output preference on tone or concision does not establish lower legal "
            "accuracy or lower overall work-product quality.",
            "The frozen risk ranking is evaluated without refitting and does not pass on this "
            "small calibration subset.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", type=Path, required=True)
    parser.add_argument("--surrogate", type=Path, required=True)
    parser.add_argument("--risk", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    result = summarize(
        json.loads(args.score.read_text()),
        json.loads(args.surrogate.read_text()),
        json.loads(args.risk.read_text()),
    )
    result["source_sha256"] = {
        "human_score": file_sha256(args.score),
        "surrogate_result": file_sha256(args.surrogate),
        "frozen_risk": file_sha256(args.risk),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
