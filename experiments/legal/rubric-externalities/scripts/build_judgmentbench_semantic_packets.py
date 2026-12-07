#!/usr/bin/env python3
"""Build outcome-blind task packets for JudgmentBench semantic mapping."""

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


def build_packets(tasks_path: Path, rubric_items_path: Path) -> dict[str, Any]:
    tasks = _read_csv(tasks_path)
    rubric_items = _read_csv(rubric_items_path)
    items_by_task: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in rubric_items:
        items_by_task[item["task_id"]].append(
            {
                "rubric_item_id": item["rubric_item_id"],
                "section": item["section"],
                "label": item["label"],
                "weight": float(item["weight"]),
                "scoring_mode": item["scoring_mode"],
                "max_score": float(item["max_score"]),
            }
        )

    packets = []
    for task in sorted(tasks, key=lambda row: row["task_id"]):
        task_id = task["task_id"]
        items = sorted(
            items_by_task[task_id],
            key=lambda item: item["rubric_item_id"],
        )
        packets.append(
            {
                "task_id": task_id,
                "task_category": task["task_category"],
                "task_type": task["task_type"],
                "task": task["task"],
                "prompt": task["prompt"],
                "rubric_items": items,
            }
        )

    missing = sorted(set(items_by_task) - {packet["task_id"] for packet in packets})
    if missing:
        raise ValueError(f"Rubric items reference unknown tasks: {missing}")
    if any(not packet["rubric_items"] for packet in packets):
        empty = [packet["task_id"] for packet in packets if not packet["rubric_items"]]
        raise ValueError(f"Tasks have no rubric items: {empty}")

    return {
        "schema_version": 1,
        "status": "OUTCOME_BLIND_SEMANTIC_PACKETS_BUILT",
        "claim_boundary": (
            "Packets contain task and rubric text only. Attorney preferences, rubric "
            "scores, constructed quality labels, and post-training outcomes are excluded."
        ),
        "input_sha256": {
            "tasks": _sha256(tasks_path),
            "rubric_items": _sha256(rubric_items_path),
        },
        "summary": {
            "tasks": len(packets),
            "rubric_items": sum(len(packet["rubric_items"]) for packet in packets),
        },
        "packets": packets,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument("--rubric-items", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_packets(args.tasks.resolve(), args.rubric_items.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
