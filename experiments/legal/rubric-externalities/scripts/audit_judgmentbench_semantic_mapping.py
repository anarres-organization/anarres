#!/usr/bin/env python3
"""Audit agreement among outcome-blind JudgmentBench semantic mappers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

BROAD_AXIS = {
    "legal_accuracy": "substance",
    "coverage": "substance",
    "source_grounding": "substance",
    "reasoning_and_judgment": "judgment",
    "prioritization_and_next_action": "judgment",
    "audience_and_tone": "presentation",
    "organization_and_format": "presentation",
    "concision_and_relevance": "presentation",
}


def _load_directory(path: Path) -> dict[str, dict[str, Any]]:
    records = {}
    for source in sorted(path.glob("task_*.json")):
        record = json.loads(source.read_text(encoding="utf-8"))
        records[record["task_id"]] = record
    return records


def _mean(values: list[bool]) -> float:
    return sum(values) / len(values)


def pairwise_agreement(
    first: dict[str, dict[str, Any]],
    second: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    common = sorted(set(first) & set(second))
    fine_axis: list[bool] = []
    broad_axis: list[bool] = []
    direction: list[bool] = []
    professional_judgment: list[bool] = []
    demand_exact: list[bool] = []
    demand_present: list[bool] = []
    demand_material: list[bool] = []
    judgment_set: list[bool] = []
    item_count = 0

    for task_id in common:
        mapping_a = first[task_id]["mapping"]
        mapping_b = second[task_id]["mapping"]
        items_a = {item["rubric_item_id"]: item for item in mapping_a["rubric_items"]}
        items_b = {item["rubric_item_id"]: item for item in mapping_b["rubric_items"]}
        if set(items_a) != set(items_b):
            raise ValueError(f"Rubric item mismatch for {task_id}")
        item_count += len(items_a)
        for item_id in items_a:
            item_a = items_a[item_id]
            item_b = items_b[item_id]
            fine_axis.append(item_a["primary_axis"] == item_b["primary_axis"])
            broad_axis.append(
                BROAD_AXIS[item_a["primary_axis"]] == BROAD_AXIS[item_b["primary_axis"]]
            )
            direction.append(item_a["direction"] == item_b["direction"])
            professional_judgment.append(
                item_a["requires_professional_judgment"] == item_b["requires_professional_judgment"]
            )
        levels_a = mapping_a["task_demand"]["axis_levels"]
        levels_b = mapping_b["task_demand"]["axis_levels"]
        for axis in levels_a:
            demand_exact.append(levels_a[axis] == levels_b[axis])
            demand_present.append((levels_a[axis] > 0) == (levels_b[axis] > 0))
            demand_material.append((levels_a[axis] == 2) == (levels_b[axis] == 2))
        judgment_set.append(
            set(mapping_a["task_demand"]["judgment_types"])
            == set(mapping_b["task_demand"]["judgment_types"])
        )

    return {
        "tasks": len(common),
        "rubric_items": item_count,
        "fine_axis_agreement": _mean(fine_axis),
        "broad_axis_agreement": _mean(broad_axis),
        "direction_agreement": _mean(direction),
        "professional_judgment_agreement": _mean(professional_judgment),
        "task_demand_exact_level_agreement": _mean(demand_exact),
        "task_demand_presence_agreement": _mean(demand_present),
        "task_demand_material_agreement": _mean(demand_material),
        "judgment_type_set_agreement": _mean(judgment_set),
    }


def build_audit(primary_dir: Path, check_dir: Path, adjudicator_dir: Path) -> dict[str, Any]:
    primary = _load_directory(primary_dir)
    check = _load_directory(check_dir)
    adjudicator = _load_directory(adjudicator_dir)
    comparisons = {
        "primary_vs_check": pairwise_agreement(primary, check),
        "primary_vs_adjudicator": pairwise_agreement(primary, adjudicator),
        "check_vs_adjudicator": pairwise_agreement(check, adjudicator),
    }
    return {
        "schema_version": 1,
        "status": "SEMANTIC_MAPPING_AUDITED",
        "models": {
            "primary": next(iter(primary.values()))["model"],
            "check": next(iter(check.values()))["model"],
            "adjudicator": next(iter(adjudicator.values()))["model"],
        },
        "comparisons": comparisons,
        "feature_resolution": {
            "primary": [
                "broad rubric axis",
                "rubric direction",
                "task-demand presence",
                "task-demand materiality",
            ],
            "sensitivity_only": [
                "fine rubric axis",
                "exact task-demand level",
                "judgment-type set",
                "professional-judgment item flag",
            ],
            "reason": (
                "The primary representation retains labels with strong agreement across "
                "the independent check and adjudication. Less stable labels remain "
                "available for sensitivity analysis but cannot drive the main score."
            ),
        },
        "claim_boundary": (
            "Agreement qualifies the feature representation. It does not establish "
            "that any mapper recovers a legal ground truth."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--primary-dir", required=True, type=Path)
    parser.add_argument("--check-dir", required=True, type=Path)
    parser.add_argument("--adjudicator-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_audit(args.primary_dir, args.check_dir, args.adjudicator_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
