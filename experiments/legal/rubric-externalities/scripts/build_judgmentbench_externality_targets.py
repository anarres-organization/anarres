#!/usr/bin/env python3
"""Build task-level rubric-preference disagreement targets from JudgmentBench."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_targets(dataset_root: Path) -> dict[str, Any]:
    preferences_path = dataset_root / "human" / "annotations_comparative_judgment.csv"
    rubrics_path = dataset_root / "human" / "annotations_rubric.csv"
    preferences = _read_csv(preferences_path)
    rubrics = _read_csv(rubrics_path)

    score_sum: defaultdict[tuple[str, str], float] = defaultdict(float)
    score_count: defaultdict[tuple[str, str], int] = defaultdict(int)
    output_score_sum: defaultdict[str, float] = defaultdict(float)
    output_score_count: defaultdict[str, int] = defaultdict(int)

    for row in rubrics:
        normalized = float(row["rubric_total_points"]) / float(row["rubric_max_points"])
        task_level = (row["task_id"], row["output_quality_level"])
        score_sum[task_level] += normalized
        score_count[task_level] += 1
        output_score_sum[row["output_id"]] += normalized
        output_score_count[row["output_id"]] += 1

    quality_means = {key: score_sum[key] / score_count[key] for key in sorted(score_sum)}
    output_means = {
        output_id: output_score_sum[output_id] / output_score_count[output_id]
        for output_id in sorted(output_score_sum)
    }

    by_task: defaultdict[str, dict[str, int]] = defaultdict(
        lambda: {
            "comparisons": 0,
            "eligible_comparisons": 0,
            "disagreements": 0,
            "task_level_rubric_ties": 0,
            "exact_output_overlap": 0,
            "exact_output_non_ties": 0,
            "exact_output_disagreements": 0,
        }
    )

    for row in preferences:
        task_id = row["task_id"]
        stats = by_task[task_id]
        stats["comparisons"] += 1
        score_a = quality_means[(task_id, row["option_a_quality_level"])]
        score_b = quality_means[(task_id, row["option_b_quality_level"])]
        if score_a == score_b:
            stats["task_level_rubric_ties"] += 1
        else:
            stats["eligible_comparisons"] += 1
            rubric_choice = "A" if score_a > score_b else "B"
            if row["preferred_option"] != rubric_choice:
                stats["disagreements"] += 1

        output_a = row["option_a_output_id"]
        output_b = row["option_b_output_id"]
        if output_a in output_means and output_b in output_means:
            stats["exact_output_overlap"] += 1
            exact_a = output_means[output_a]
            exact_b = output_means[output_b]
            if exact_a != exact_b:
                stats["exact_output_non_ties"] += 1
                exact_choice = "A" if exact_a > exact_b else "B"
                if row["preferred_option"] != exact_choice:
                    stats["exact_output_disagreements"] += 1

    tasks = []
    for task_id, stats in sorted(by_task.items()):
        eligible = stats["eligible_comparisons"]
        exact_non_ties = stats["exact_output_non_ties"]
        tasks.append(
            {
                "task_id": task_id,
                **stats,
                "disagreement_rate": stats["disagreements"] / eligible if eligible else None,
                "exact_output_disagreement_rate": (
                    stats["exact_output_disagreements"] / exact_non_ties if exact_non_ties else None
                ),
                "quality_level_mean_rubric_score": {
                    quality: quality_means[(task_id, quality)]
                    for quality in ("intermediate", "good", "excellent")
                },
            }
        )

    eligible_total = sum(task["eligible_comparisons"] for task in tasks)
    disagreements_total = sum(task["disagreements"] for task in tasks)
    exact_total = sum(task["exact_output_non_ties"] for task in tasks)
    exact_disagreements = sum(task["exact_output_disagreements"] for task in tasks)

    return {
        "schema_version": 1,
        "status": "RETROSPECTIVE_TARGETS_BUILT",
        "target": {
            "name": "task_level_rubric_preference_disagreement",
            "definition": (
                "For each task and constructed quality level, average normalized attorney "
                "rubric scores. For every attorney preference comparison, identify which "
                "quality level has the higher task-level mean rubric score. A disagreement "
                "occurs when the attorney prefers the other output. Exact task-level ties "
                "are excluded."
            ),
            "independent_unit": "legal task",
            "evidence_tier": "retrospective model development",
        },
        "summary": {
            "tasks": len(tasks),
            "attorney_preferences": len(preferences),
            "eligible_preferences": eligible_total,
            "task_level_rubric_ties": len(preferences) - eligible_total,
            "disagreements": disagreements_total,
            "disagreement_rate": disagreements_total / eligible_total,
            "exact_output_non_tied_comparisons": exact_total,
            "exact_output_disagreements": exact_disagreements,
            "exact_output_disagreement_rate": exact_disagreements / exact_total,
        },
        "interpretation": [
            (
                "The primary target uses all released attorney preferences but compares "
                "quality-level rubric means rather than rubric scores on each exact pair."
            ),
            (
                "The exact-output sensitivity is more direct but has substantially fewer "
                "comparisons and remains nested within the same 30 tasks."
            ),
            (
                "These data can develop a task-level disagreement prior. A future frozen "
                "post-training run is required to test preference externalities prospectively."
            ),
        ],
        "input_sha256": {
            "preferences": _sha256(preferences_path),
            "rubrics": _sha256(rubrics_path),
        },
        "tasks": tasks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_targets(args.dataset_root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
