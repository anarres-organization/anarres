#!/usr/bin/env python3
"""Estimate split-half stability of the JudgmentBench disagreement target."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _rank(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    start = 0
    while start < len(values):
        end = start + 1
        while end < len(values) and values[order[end]] == values[order[start]]:
            end += 1
        ranks[order[start:end]] = (start + end - 1) / 2.0
        start = end
    return ranks


def _correlation(first: np.ndarray, second: np.ndarray) -> float:
    if first.std() == 0 or second.std() == 0:
        return 0.0
    return float(np.corrcoef(first, second)[0, 1])


def _labels(dataset_root: Path) -> dict[str, list[dict[str, Any]]]:
    rubrics = _read_csv(dataset_root / "human" / "annotations_rubric.csv")
    preferences = _read_csv(dataset_root / "human" / "annotations_comparative_judgment.csv")
    score_sum: defaultdict[tuple[str, str], float] = defaultdict(float)
    score_count: defaultdict[tuple[str, str], int] = defaultdict(int)
    for row in rubrics:
        key = (row["task_id"], row["output_quality_level"])
        score_sum[key] += float(row["rubric_total_points"]) / float(row["rubric_max_points"])
        score_count[key] += 1
    mean_score = {key: score_sum[key] / score_count[key] for key in score_sum}

    by_task: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in preferences:
        key_a = (row["task_id"], row["option_a_quality_level"])
        key_b = (row["task_id"], row["option_b_quality_level"])
        if mean_score[key_a] == mean_score[key_b]:
            continue
        rubric_choice = "A" if mean_score[key_a] > mean_score[key_b] else "B"
        pair = "--".join(sorted([row["option_a_quality_level"], row["option_b_quality_level"]]))
        by_task[row["task_id"]].append(
            {
                "annotation_id": row["annotation_id"],
                "quality_pair": pair,
                "disagreement": int(row["preferred_option"] != rubric_choice),
            }
        )
    return dict(by_task)


def build_audit(dataset_root: Path, splits: int = 500) -> dict[str, Any]:
    by_task = _labels(dataset_root)
    task_ids = sorted(by_task)
    pearson = []
    spearman = []
    mean_absolute_difference = []
    for split in range(splits):
        first_rates = []
        second_rates = []
        for task_id in task_ids:
            by_pair: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in by_task[task_id]:
                by_pair[row["quality_pair"]].append(row)
            halves = [[], []]
            for rows in by_pair.values():
                ordered = sorted(
                    rows,
                    key=lambda row: hashlib.sha256(
                        f"{split}|{row['annotation_id']}".encode()
                    ).hexdigest(),
                )
                for index, row in enumerate(ordered):
                    halves[index % 2].append(row["disagreement"])
            first_rates.append(sum(halves[0]) / len(halves[0]))
            second_rates.append(sum(halves[1]) / len(halves[1]))
        first = np.asarray(first_rates)
        second = np.asarray(second_rates)
        pearson.append(_correlation(first, second))
        spearman.append(_correlation(_rank(first), _rank(second)))
        mean_absolute_difference.append(float(np.mean(np.abs(first - second))))

    def summary(values: list[float]) -> dict[str, float]:
        return {
            "median": float(np.median(values)),
            "lower_2_5pct": float(np.quantile(values, 0.025)),
            "upper_97_5pct": float(np.quantile(values, 0.975)),
        }

    median_pearson = float(np.median(pearson))
    spearman_brown = 2 * median_pearson / (1 + median_pearson) if median_pearson > -1 else None
    return {
        "schema_version": 1,
        "status": "TARGET_RELIABILITY_AUDITED",
        "independent_unit": "legal task",
        "tasks": len(task_ids),
        "eligible_preferences": sum(len(rows) for rows in by_task.values()),
        "method": (
            "Within each task and quality-pair stratum, assign attorney comparisons "
            "to two halves by a seeded SHA-256 order. Repeat 500 times and correlate "
            "task disagreement rates across halves."
        ),
        "pearson_split_half": summary(pearson),
        "spearman_split_half": summary(spearman),
        "mean_absolute_rate_difference": summary(mean_absolute_difference),
        "spearman_brown_from_median_pearson": spearman_brown,
        "claim_boundary": (
            "Split-half stability measures repeatability of this released disagreement "
            "target. It does not establish validity for post-training externalities."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_audit(args.dataset_root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
