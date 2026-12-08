#!/usr/bin/env python3
"""Build task-held-out attorney-preference data for a reward model."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, values: list[dict]) -> None:
    path.write_text("".join(json.dumps(value, sort_keys=True) + "\n" for value in values))


def candidate_prompt(task: dict[str, str], context: str) -> str:
    return f"""Evaluate the legal work produced for this task.

Task prompt:
{task["prompt"]}

Reference documents:
{context or "[No supporting documents]"}

Legal work:
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    protocol = json.loads(args.protocol.read_text())
    if protocol.get("status") != "FROZEN_PENDING_EXECUTION":
        raise ValueError("reward-model protocol is not frozen for execution")
    expected = protocol["source"]["sha256"]
    inputs = {
        "tasks.csv": args.tasks,
        "outputs.csv": args.outputs,
        "annotations_comparative_judgment.csv": args.annotations,
    }
    for name, path in inputs.items():
        if sha256(path) != expected[name]:
            raise ValueError(f"source hash mismatch: {name}")

    tasks = {row["task_id"]: row for row in rows(args.tasks)}
    outputs = {row["output_id"]: row["output_text"] for row in rows(args.outputs)}
    annotations = rows(args.annotations)
    context = json.loads(args.context.read_text())

    split_tasks = {
        "fit": set(protocol["task_split"]["fit_tasks"]),
        "qualification": set(protocol["task_split"]["qualification_tasks"]),
        "holdout": set(protocol["task_split"]["holdout_tasks"]),
    }
    all_tasks = set().union(*split_tasks.values())
    if set(tasks) != all_tasks:
        raise ValueError("protocol task split does not cover the released tasks exactly")
    if any(
        split_tasks[left] & split_tasks[right]
        for left in split_tasks
        for right in split_tasks
        if left < right
    ):
        raise ValueError("protocol task splits overlap")

    labeled = {"fit": [], "qualification": []}
    holdout = []
    panel_ids = {
        row["annotation_id"]
        for row in json.loads(
            (args.protocol.parent / "data" / "judgmentbench-qualification-panel.json").read_text()
        )["annotations"]
        if row["split"] == "holdout"
    }
    for annotation in annotations:
        task_id = annotation["task_id"]
        split = next(name for name, members in split_tasks.items() if task_id in members)
        prompt = candidate_prompt(tasks[task_id], context["tasks"][task_id]["retrieved_text"])
        common = {
            "annotation_id": annotation["annotation_id"],
            "task_id": task_id,
            "prompt": prompt,
        }
        if split == "holdout":
            holdout.append(
                {
                    **common,
                    "output_a_id": annotation["option_a_output_id"],
                    "output_a": outputs[annotation["option_a_output_id"]],
                    "output_b_id": annotation["option_b_output_id"],
                    "output_b": outputs[annotation["option_b_output_id"]],
                    "frozen_direct_comparison_panel": annotation["annotation_id"] in panel_ids,
                }
            )
            continue
        preferred = annotation["preferred_output_id"]
        other = (
            annotation["option_b_output_id"]
            if preferred == annotation["option_a_output_id"]
            else annotation["option_a_output_id"]
        )
        labeled[split].append(
            {
                **common,
                "chosen_output_id": preferred,
                "chosen": outputs[preferred],
                "rejected_output_id": other,
                "rejected": outputs[other],
            }
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.output_dir / "fit.jsonl", labeled["fit"])
    write_jsonl(args.output_dir / "qualification.jsonl", labeled["qualification"])
    write_jsonl(args.output_dir / "holdout-inputs.jsonl", holdout)
    manifest = {
        "artifact": "JUDGMENTBENCH_REWARD_DATA_MANIFEST_V1",
        "protocol_sha256": sha256(args.protocol),
        "source_sha256": {name: sha256(path) for name, path in inputs.items()},
        "context_sha256": sha256(args.context),
        "counts": {
            "fit_tasks": len(split_tasks["fit"]),
            "fit_pairs": len(labeled["fit"]),
            "qualification_tasks": len(split_tasks["qualification"]),
            "qualification_pairs": len(labeled["qualification"]),
            "holdout_tasks": len(split_tasks["holdout"]),
            "holdout_pairs": len(holdout),
            "frozen_direct_comparison_panel_pairs": sum(
                row["frozen_direct_comparison_panel"] for row in holdout
            ),
        },
        "holdout_labels_exported": False,
    }
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()
