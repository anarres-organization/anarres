#!/usr/bin/env python3
"""Build task packets for the optional JudgmentBench attorney comments."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def build_packets(
    tasks_path: Path,
    rubric_items_path: Path,
    preferences_path: Path,
) -> dict[str, Any]:
    tasks = {row["task_id"]: row for row in _read_csv(tasks_path)}
    items_by_task: defaultdict[str, list[dict[str, str]]] = defaultdict(list)
    for row in _read_csv(rubric_items_path):
        items_by_task[row["task_id"]].append(
            {
                "rubric_item_id": row["rubric_item_id"],
                "section": row["section"],
                "label": row["label"],
            }
        )
    comments_by_task: defaultdict[str, list[dict[str, str]]] = defaultdict(list)
    for row in _read_csv(preferences_path):
        comment_a = row["comment_a"].strip()
        comment_b = row["comment_b"].strip()
        if not comment_a and not comment_b:
            continue
        comments_by_task[row["task_id"]].append(
            {
                "annotation_id": row["annotation_id"],
                "comment_a": comment_a,
                "comment_b": comment_b,
            }
        )

    packets = []
    for task_id in sorted(comments_by_task):
        task = tasks[task_id]
        packets.append(
            {
                "task_id": task_id,
                "task": task["task"],
                "prompt": task["prompt"],
                "rubric_items": sorted(
                    items_by_task[task_id],
                    key=lambda item: item["rubric_item_id"],
                ),
                "comments": sorted(
                    comments_by_task[task_id],
                    key=lambda comment: comment["annotation_id"],
                ),
            }
        )
    return {
        "schema_version": 1,
        "status": "OPTIONAL_COMMENT_PACKETS_BUILT",
        "claim_boundary": (
            "Comments are optional outcome-side explanations. They can identify possible "
            "mechanisms but cannot enter a predictor intended for use before training."
        ),
        "summary": {
            "tasks": len(packets),
            "commented_comparisons": sum(len(packet["comments"]) for packet in packets),
        },
        "packets": packets,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument("--rubric-items", required=True, type=Path)
    parser.add_argument("--preferences", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_packets(args.tasks, args.rubric_items, args.preferences)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
