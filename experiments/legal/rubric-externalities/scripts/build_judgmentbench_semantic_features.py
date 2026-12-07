#!/usr/bin/env python3
"""Build stable task-level predictors from JudgmentBench semantic maps."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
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
BROAD_GROUPS = ("substance", "judgment", "presentation")


def _normalize(values: dict[str, float]) -> dict[str, float]:
    total = sum(values.values())
    if total <= 0:
        return {key: 0.0 for key in values}
    return {key: value / total for key, value in values.items()}


def build_features(
    packets_path: Path,
    mappings_dir: Path,
    targets_path: Path,
) -> dict[str, Any]:
    packet_document = json.loads(packets_path.read_text(encoding="utf-8"))
    targets = json.loads(targets_path.read_text(encoding="utf-8"))
    target_by_task = {task["task_id"]: task for task in targets["tasks"]}
    packet_by_task = {packet["task_id"]: packet for packet in packet_document["packets"]}
    tasks = []

    for task_id in sorted(packet_by_task):
        record_path = mappings_dir / f"{task_id}.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        mapping = record["mapping"]
        packet = packet_by_task[task_id]
        source_items = {item["rubric_item_id"]: item for item in packet["rubric_items"]}

        rubric_by_group: defaultdict[str, float] = defaultdict(float)
        direction_weight: defaultdict[str, float] = defaultdict(float)
        for item in mapping["rubric_items"]:
            weight = abs(float(source_items[item["rubric_item_id"]]["weight"]))
            rubric_by_group[BROAD_AXIS[item["primary_axis"]]] += weight
            direction_weight[item["direction"]] += weight
        rubric_share = _normalize({group: rubric_by_group[group] for group in BROAD_GROUPS})
        direction_share = _normalize(dict(direction_weight))

        levels = mapping["task_demand"]["axis_levels"]
        demand_by_group = {
            group: sum(level for axis, level in levels.items() if BROAD_AXIS[axis] == group)
            for group in BROAD_GROUPS
        }
        demand_share = _normalize(demand_by_group)
        alignment = sum(min(demand_share[group], rubric_share[group]) for group in BROAD_GROUPS)
        material_groups = {
            group: any(level == 2 and BROAD_AXIS[axis] == group for axis, level in levels.items())
            for group in BROAD_GROUPS
        }
        missing_material_groups = sum(
            material_groups[group] and rubric_share[group] == 0 for group in BROAD_GROUPS
        )
        target = target_by_task[task_id]
        tasks.append(
            {
                "task_id": task_id,
                "task_category": packet["task_category"],
                "task_type": packet["task_type"],
                "target": {
                    "disagreements": target["disagreements"],
                    "eligible_comparisons": target["eligible_comparisons"],
                    "disagreement_rate": target["disagreement_rate"],
                },
                "features": {
                    "rubric_demand_mismatch": 1.0 - alignment,
                    "missing_material_groups": int(missing_material_groups),
                    "judgment_demand_share": demand_share["judgment"],
                    "judgment_rubric_share": rubric_share["judgment"],
                    "judgment_gap": max(
                        0.0,
                        demand_share["judgment"] - rubric_share["judgment"],
                    ),
                    "presentation_demand_share": demand_share["presentation"],
                    "presentation_rubric_share": rubric_share["presentation"],
                    "presentation_gap": max(
                        0.0,
                        demand_share["presentation"] - rubric_share["presentation"],
                    ),
                    "required_content_reward_share": direction_share.get(
                        "reward_required_content", 0.0
                    ),
                    "qualitative_reward_share": direction_share.get(
                        "reward_qualitative_quality", 0.0
                    ),
                    "error_or_excess_penalty_share": direction_share.get("penalize_error", 0.0)
                    + direction_share.get("penalize_excess", 0.0),
                    "format_share": direction_share.get("prescribe_format", 0.0),
                    "rubric_item_count": len(mapping["rubric_items"]),
                },
            }
        )

    return {
        "schema_version": 1,
        "status": "STABLE_SEMANTIC_FEATURES_BUILT",
        "independent_unit": "legal task",
        "feature_resolution": (
            "Primary features use broad axes, rubric direction, and binary task-demand "
            "structure retained after independent mapping audit."
        ),
        "tasks": tasks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--packets", required=True, type=Path)
    parser.add_argument("--mappings-dir", required=True, type=Path)
    parser.add_argument("--targets", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_features(args.packets, args.mappings_dir, args.targets)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
