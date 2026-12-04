#!/usr/bin/env python3
"""Freeze an outcome-blind, length-stratified subset for human calibration."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from run_blinded_judges import build_comparisons

STUDY_ID = "lab-rubric-externalities-human-calibration-v1"
QUOTAS = {"Contracts": 2, "General": 6}


def evenly_spaced(rows: list[dict], count: int) -> list[dict]:
    if count < 1 or count > len(rows):
        raise ValueError("calibration quota must fit inside the candidate panel")
    ordered = sorted(rows, key=lambda row: (row["prompt_characters"], row["selection_hash"]))
    if count == 1:
        return [ordered[len(ordered) // 2]]
    indices = [round(index * (len(ordered) - 1) / (count - 1)) for index in range(count)]
    if len(set(indices)) != count:
        raise ValueError("evenly spaced selection produced duplicate positions")
    return [ordered[index] for index in indices]


def select(rows: list[dict]) -> list[dict]:
    selected = []
    for suite, quota in QUOTAS.items():
        selected.extend(evenly_spaced([row for row in rows if row["suite"] == suite], quota))
    return sorted(selected, key=lambda row: (row["suite"], row["prompt_characters"]))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--harvey-root", type=Path, required=True)
    parser.add_argument("--ivo-root", type=Path, required=True)
    parser.add_argument("--human-panel", type=Path, default=Path("data/human-review-panel.json"))
    parser.add_argument("--eligibility", type=Path, default=Path("data/panel-eligibility.json"))
    parser.add_argument("--output", type=Path, default=Path("data/human-calibration-panel.json"))
    args = parser.parse_args()

    panel = json.loads(args.human_panel.read_text())
    eligibility = json.loads(args.eligibility.read_text())
    comparisons = {
        row["task_id"]: row
        for row in build_comparisons(args.harvey_root, args.ivo_root, panel, eligibility)
        if row["checkpoint"] == "step_70"
    }
    candidates = []
    for row in panel["tasks"]:
        comparison = comparisons[row["task_id"]]
        candidates.append(
            {
                **row,
                "prompt_characters": len(comparison["prompt"]),
                "pair_id": comparison["pair_id"],
            }
        )
    chosen = select(candidates)
    value = {
        "schema_version": 1,
        "study_id": STUDY_ID,
        "status": "FROZEN_BEFORE_HUMAN_REVIEW",
        "comparison": "start_vs_step_70",
        "candidate_panel_tasks": len(candidates),
        "quotas": QUOTAS,
        "selection_rule": "Within each LAB lane, sort the frozen candidate panel by rendered pair length and select evenly spaced order statistics. Break exact length ties by the previously frozen selection hash.",
        "selection_excludes": [
            "independent quality judgments",
            "model-judge outputs",
            "checkpoint identity",
            "original criterion outcomes",
        ],
        "tasks": chosen,
    }
    value["tasks_sha256"] = hashlib.sha256(
        json.dumps([row["task_id"] for row in chosen], separators=(",", ":")).encode()
    ).hexdigest()
    args.output.write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(value, indent=2))


if __name__ == "__main__":
    main()
