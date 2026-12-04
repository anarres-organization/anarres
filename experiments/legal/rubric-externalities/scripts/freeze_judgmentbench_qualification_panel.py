#!/usr/bin/env python3
"""Freeze a task-held-out JudgmentBench panel without reading preference outcomes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


SEED = "lab-rubric-externalities-judgmentbench-qualification-v1"
PAIR_TYPES = ("intermediate_good", "intermediate_excellent", "good_excellent")


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def digest(*parts: str) -> str:
    return hashlib.sha256("|".join((SEED, *parts)).encode()).hexdigest()


def pair_type(row: dict[str, str]) -> str:
    levels = sorted(
        (row["option_a_quality_level"], row["option_b_quality_level"]),
        key=("intermediate", "good", "excellent").index,
    )
    return "_".join(levels)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    tasks = {row["task_id"]: row for row in rows(args.tasks)}
    annotations = rows(args.annotations)
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in annotations:
        grouped[(row["task_id"], pair_type(row))].append(row)

    if len(tasks) != 30:
        raise ValueError(f"expected 30 JudgmentBench tasks, found {len(tasks)}")
    missing = [
        (task_id, kind)
        for task_id in tasks
        for kind in PAIR_TYPES
        if not grouped[(task_id, kind)]
    ]
    if missing:
        raise ValueError(f"missing task/pair-type strata: {missing}")

    task_ids_by_category: dict[str, list[str]] = defaultdict(list)
    for task_id, task in tasks.items():
        task_ids_by_category[task["task_category"]].append(task_id)
    for category in task_ids_by_category:
        task_ids_by_category[category].sort(key=lambda task_id: digest("task", category, task_id))

    holdout_quota = {"Transactional": 6, "Litigation": 6}
    split_by_task: dict[str, str] = {}
    for category, task_ids in task_ids_by_category.items():
        quota = holdout_quota[category]
        for index, task_id in enumerate(task_ids):
            split_by_task[task_id] = "holdout" if index < quota else "development"

    selected = []
    for task_id in sorted(tasks):
        for kind in PAIR_TYPES:
            candidates = sorted(
                grouped[(task_id, kind)],
                key=lambda row: digest("pair", task_id, kind, row["annotation_id"]),
            )
            chosen = candidates[0]
            selected.append(
                {
                    "annotation_id": chosen["annotation_id"],
                    "option_a_output_id": chosen["option_a_output_id"],
                    "option_b_output_id": chosen["option_b_output_id"],
                    "task_id": task_id,
                    "task_category": tasks[task_id]["task_category"],
                    "task_type": tasks[task_id]["task_type"],
                    "pair_type": kind,
                    "split": split_by_task[task_id],
                }
            )

    result = {
        "artifact": "JUDGMENTBENCH_QUALIFICATION_PANEL_V1",
        "status": "FROZEN_WITHOUT_READING_ATTORNEY_PREFERENCE_OUTCOMES",
        "seed": SEED,
        "selection": (
            "One annotation per task and constructed-quality pair type, selected by a "
            "pinned SHA-256 order. Tasks, rather than output pairs, are held out."
        ),
        "development_use": (
            "Prompt and judge development only; attorney preference labels may be inspected."
        ),
        "holdout_use": (
            "Final judge qualification after the prompt, model list, and decision rule are frozen."
        ),
        "outcome_fields_excluded_from_selection": [
            "preferred_output_id",
            "preferred_option",
            "comments",
            "time_spent_seconds",
        ],
        "counts": {
            "annotations": len(selected),
            "tasks": len({row["task_id"] for row in selected}),
            "by_split": dict(sorted(Counter(row["split"] for row in selected).items())),
            "tasks_by_split": dict(sorted(Counter(split_by_task.values()).items())),
            "by_category": dict(
                sorted(Counter(row["task_category"] for row in selected).items())
            ),
            "by_pair_type": dict(sorted(Counter(row["pair_type"] for row in selected).items())),
        },
        "annotations": selected,
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
