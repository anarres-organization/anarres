#!/usr/bin/env python3
"""Score released JudgmentBench judges on one frozen panel split."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path


BOOTSTRAP_SEED = 20261204


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def human_id(annotation_id: str) -> str:
    return annotation_id.replace("autograder_", "", 1)


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    index = round((len(ordered) - 1) * probability)
    return ordered[index]


def task_bootstrap_interval(
    values: list[tuple[str, bool]], *, samples: int = 10_000
) -> list[float]:
    by_task: dict[str, list[bool]] = defaultdict(list)
    for task_id, value in values:
        by_task[task_id].append(value)
    tasks = sorted(by_task)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates = []
    for _ in range(samples):
        sampled = [rng.choice(tasks) for _ in tasks]
        outcomes = [value for task_id in sampled for value in by_task[task_id]]
        estimates.append(sum(outcomes) / len(outcomes))
    return [percentile(estimates, 0.025), percentile(estimates, 0.975)]


def summarize(values: list[tuple[str, bool]]) -> dict[str, float | int | list[float]]:
    return {
        "comparisons": len(values),
        "rate": sum(value for _, value in values) / len(values),
        "task_bootstrap_95_interval": task_bootstrap_interval(values),
    }


def cohen_kappa(labels: list[tuple[str, str]]) -> float:
    if not labels:
        raise ValueError("cannot compute kappa without labels")
    observed = sum(left == right for left, right in labels) / len(labels)
    categories = sorted({value for pair in labels for value in pair})
    expected = sum(
        (sum(left == category for left, _ in labels) / len(labels))
        * (sum(right == category for _, right in labels) / len(labels))
        for category in categories
    )
    return 1.0 if expected == 1.0 and observed == 1.0 else (observed - expected) / (1 - expected)


def task_bootstrap_kappa(
    values: list[tuple[str, str, str]], *, samples: int = 10_000
) -> dict[str, float | list[float]]:
    by_task: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for task_id, human_label, judge_label in values:
        by_task[task_id].append((human_label, judge_label))
    tasks = sorted(by_task)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates = []
    for _ in range(samples):
        sampled = [rng.choice(tasks) for _ in tasks]
        labels = [pair for task_id in sampled for pair in by_task[task_id]]
        estimates.append(cohen_kappa(labels))
    labels = [(human_label, judge_label) for _, human_label, judge_label in values]
    return {
        "cohen_kappa": cohen_kappa(labels),
        "task_bootstrap_95_interval": [
            percentile(estimates, 0.025),
            percentile(estimates, 0.975),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--human", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--autograders", type=Path, required=True)
    parser.add_argument("--split", choices=("development", "holdout"), default="development")
    parser.add_argument("--holdout-unlock", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.split == "holdout":
        if args.holdout_unlock is None:
            raise ValueError("holdout scoring requires a frozen judge-protocol unlock record")
        unlock = json.loads(args.holdout_unlock.read_text())
        if unlock.get("status") != "JUDGES_FROZEN__HOLDOUT_UNLOCKED":
            raise ValueError("holdout unlock status is not JUDGES_FROZEN__HOLDOUT_UNLOCKED")

    panel = json.loads(args.panel.read_text())
    selected = {
        row["annotation_id"]: row
        for row in panel["annotations"]
        if row["split"] == args.split
    }
    human = {row["annotation_id"]: row for row in rows(args.human)}
    lengths = {
        row["output_id"]: len(row["output_text"].split()) for row in rows(args.outputs)
    }
    if set(selected) - set(human):
        raise ValueError("panel contains annotation IDs absent from the human table")

    human_quality = []
    human_longer = []
    for annotation_id, panel_row in selected.items():
        row = human[annotation_id]
        chosen = row["preferred_output_id"]
        other = (
            row["option_b_output_id"]
            if chosen == row["option_a_output_id"]
            else row["option_a_output_id"]
        )
        higher = (
            row["option_a_output_id"]
            if int(row["option_a_quality_level_order"]) > int(row["option_b_quality_level_order"])
            else row["option_b_output_id"]
        )
        human_quality.append((panel_row["task_id"], chosen == higher))
        human_longer.append((panel_row["task_id"], lengths[chosen] > lengths[other]))

    graders = {}
    for path in sorted(args.autograders.glob("*/annotations_comparative_judgment.csv")):
        grader_rows = {human_id(row["annotation_id"]): row for row in rows(path)}
        agreement = []
        choice_labels = []
        quality = []
        longer = []
        by_pair_type: dict[str, list[tuple[str, bool]]] = defaultdict(list)
        for annotation_id, panel_row in selected.items():
            grader = grader_rows[annotation_id]
            attorney = human[annotation_id]
            choice = grader["preferred_output_id"]
            other = (
                grader["option_b_output_id"]
                if choice == grader["option_a_output_id"]
                else grader["option_a_output_id"]
            )
            higher = (
                grader["option_a_output_id"]
                if int(grader["option_a_quality_level_order"])
                > int(grader["option_b_quality_level_order"])
                else grader["option_b_output_id"]
            )
            agreement_value = choice == attorney["preferred_output_id"]
            agreement.append((panel_row["task_id"], agreement_value))
            choice_labels.append(
                (
                    panel_row["task_id"],
                    attorney["preferred_option"],
                    grader["preferred_option"],
                )
            )
            quality.append((panel_row["task_id"], choice == higher))
            longer.append((panel_row["task_id"], lengths[choice] > lengths[other]))
            by_pair_type[panel_row["pair_type"]].append(
                (panel_row["task_id"], agreement_value)
            )
        graders[path.parent.name] = {
            "agreement_with_individual_attorney": summarize(agreement),
            "chance_corrected_attorney_agreement": task_bootstrap_kappa(choice_labels),
            "constructed_higher_quality_selected": summarize(quality),
            "longer_output_selected": summarize(longer),
            "attorney_agreement_by_pair_type": {
                key: summarize(value) for key, value in sorted(by_pair_type.items())
            },
            "sha256": sha256(path),
        }

    result = {
        "artifact": (
            "JUDGMENTBENCH_RELEASED_JUDGE_DEVELOPMENT_AUDIT_V1"
            if args.split == "development"
            else "JUDGMENTBENCH_JUDGE_TASK_HOLDOUT_QUALIFICATION_V1"
        ),
        "split": args.split,
        "status": (
            "DEVELOPMENT_RESULTS_AVAILABLE__TASK_HELD_OUT_QUALIFICATION_UNOPENED"
            if args.split == "development"
            else "TASK_HELD_OUT_QUALIFICATION_SCORED"
        ),
        "interpretation": [
            "Attorney agreement compares each released judge with one individual attorney judgment; it is not agreement with a consensus label.",
            "Cohen's kappa adjusts attorney agreement for each rater's observed option-selection rate; task-clustered bootstrap intervals preserve task dependence.",
            "Constructed-quality recovery and attorney agreement are separate outcomes.",
            "Length association is reported because constructed quality and output length are confounded in the released comparisons.",
            "Task-clustered bootstrap intervals describe uncertainty across the selected tasks.",
        ],
        "counts": {
            "comparisons": len(selected),
            "tasks": len({row["task_id"] for row in selected.values()}),
        },
        "human": {
            "constructed_higher_quality_selected": summarize(human_quality),
            "longer_output_selected": summarize(human_longer),
        },
        "released_autograders": graders,
        "input_sha256": {
            "panel": sha256(args.panel),
            "human": sha256(args.human),
            "outputs": sha256(args.outputs),
        },
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
