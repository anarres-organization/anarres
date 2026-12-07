#!/usr/bin/env python3
"""Score frozen task rankings on released JudgmentBench stress tests."""

from __future__ import annotations

import argparse
import csv
import json
import math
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


def _spearman(outcome: np.ndarray, score: np.ndarray) -> float:
    outcome_rank = _rank(outcome)
    score_rank = _rank(score)
    if outcome_rank.std() == 0.0 or score_rank.std() == 0.0:
        return 0.0
    return float(np.corrcoef(outcome_rank, score_rank)[0, 1])


def _top_capture(events: np.ndarray, score: np.ndarray, fraction: float = 0.2) -> float:
    count = max(1, math.ceil(len(score) * fraction))
    selected = np.argsort(-score, kind="mergesort")[:count]
    total = float(events.sum())
    return float(events[selected].sum()) / total if total else 0.0


def _evaluate(
    task_rows: list[dict[str, Any]],
    frozen_scores: dict[str, float],
) -> dict[str, Any]:
    eligible = [row for row in task_rows if row["events"] + row["non_events"] > 0]
    task_ids = [row["task_id"] for row in eligible]
    events = np.asarray([row["events"] for row in eligible], dtype=float)
    totals = np.asarray([row["events"] + row["non_events"] for row in eligible], dtype=float)
    rates = events / totals
    scores = np.asarray([frozen_scores[task_id] for task_id in task_ids], dtype=float)
    result = {
        "tasks": len(eligible),
        "comparisons": int(totals.sum()),
        "events": int(events.sum()),
        "event_rate": float(events.sum() / totals.sum()),
        "task_rank_correlation": _spearman(rates, scores),
        "top_20pct_event_capture": _top_capture(events, scores),
        "uninformative_top_20pct_capture": 0.2,
    }

    rng = np.random.default_rng(20261208)
    bootstrap: defaultdict[str, list[float]] = defaultdict(list)
    for _ in range(2000):
        indices = rng.integers(0, len(eligible), size=len(eligible))
        bootstrap["task_rank_correlation"].append(_spearman(rates[indices], scores[indices]))
        bootstrap["top_20pct_event_capture"].append(_top_capture(events[indices], scores[indices]))
    result["fixed_score_complete_task_bootstrap_95pct"] = {
        name: [float(np.quantile(values, 0.025)), float(np.quantile(values, 0.975))]
        for name, values in bootstrap.items()
    }
    result["task_outcomes"] = [
        {
            **row,
            "rate": row["events"] / (row["events"] + row["non_events"]),
            "frozen_rank_score": frozen_scores[row["task_id"]],
        }
        for row in eligible
    ]
    return result


def _mixed_quality(
    preferences_path: Path,
    rubrics_path: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    scores = {}
    for row in _read_csv(rubrics_path):
        maximum = float(row["rubric_max_points"])
        scores[row["output_id"]] = float(row["rubric_total_points"]) / maximum
    task_counts: defaultdict[str, dict[str, int]] = defaultdict(
        lambda: {"events": 0, "non_events": 0, "ties": 0}
    )
    for row in _read_csv(preferences_path):
        score_a = scores[row["option_a_output_id"]]
        score_b = scores[row["option_b_output_id"]]
        if score_a == score_b:
            task_counts[row["task_id"]]["ties"] += 1
            continue
        preferred_score = score_a if row["preferred_option"] == "A" else score_b
        other_score = score_b if row["preferred_option"] == "A" else score_a
        key = "events" if preferred_score < other_score else "non_events"
        task_counts[row["task_id"]][key] += 1
    task_rows = [{"task_id": task_id, **counts} for task_id, counts in task_counts.items()]
    return {
        "rubric_model": "GPT-5.4",
        "preference_model": "GPT-5.4",
        "rubric_preference_pairs": len(_read_csv(preferences_path)),
        "rubric_ties": sum(row["ties"] for row in task_rows),
        "claim_boundary": (
            "The same model supplied the rubric and preference judgments. This is a "
            "distribution-shift stress test, not independent human validation."
        ),
    }, task_rows


def _length_intervention(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    flip_counts: defaultdict[str, dict[str, int]] = defaultdict(
        lambda: {"events": 0, "non_events": 0}
    )
    endpoint_counts: defaultdict[str, dict[str, int]] = defaultdict(
        lambda: {"events": 0, "non_events": 0}
    )
    for row in _read_csv(path):
        before = int(row["human_E_win_before"])
        after = int(row["human_E_win_after"])
        flip_key = "events" if before == 1 and after == 0 else "non_events"
        endpoint_key = "events" if after == 0 else "non_events"
        flip_counts[row["task_id"]][flip_key] += 1
        endpoint_counts[row["task_id"]][endpoint_key] += 1
    flips = [{"task_id": task_id, **counts} for task_id, counts in flip_counts.items()]
    endpoints = [{"task_id": task_id, **counts} for task_id, counts in endpoint_counts.items()]
    return flips, endpoints


def _exact_attorney(targets_path: Path) -> list[dict[str, Any]]:
    source = json.loads(targets_path.read_text(encoding="utf-8"))
    return [
        {
            "task_id": row["task_id"],
            "events": row["exact_output_disagreements"],
            "non_events": (row["exact_output_non_ties"] - row["exact_output_disagreements"]),
        }
        for row in source["tasks"]
    ]


def build_result(
    freeze_path: Path,
    mixed_preferences_path: Path,
    mixed_rubrics_path: Path,
    length_annotations_path: Path,
    original_targets_path: Path,
) -> dict[str, Any]:
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    frozen_scores = {
        row["task_id"]: float(row["richer_primary_rank_score"])
        for row in freeze["frozen_task_rankings"]
    }
    mixed_metadata, mixed_rows = _mixed_quality(mixed_preferences_path, mixed_rubrics_path)
    flips, endpoints = _length_intervention(length_annotations_path)
    return {
        "schema_version": 1,
        "status": "PUBLIC_STRESS_TESTS_SCORED",
        "freeze_sha256": freeze["source_model_sha256"],
        "tests": {
            "exact_output_attorney_rubric_preference_disagreement": _evaluate(
                _exact_attorney(original_targets_path), frozen_scores
            ),
            "attorney_length_intervention_flip_away_from_excellent": _evaluate(
                flips, frozen_scores
            ),
            "attorney_length_intervention_lower_output_preferred": _evaluate(
                endpoints, frozen_scores
            ),
            "mixed_quality_model_rubric_preference_disagreement": {
                **mixed_metadata,
                **_evaluate(mixed_rows, frozen_scores),
            },
        },
        "claim_boundary": (
            "The original exact-output and length-intervention tests contain attorney "
            "preferences. The mixed-quality test contains model judgments only. These "
            "released stress tests qualify the measurement hypothesis but cannot replace "
            "a frozen test on a new post-training intervention."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", required=True, type=Path)
    parser.add_argument("--mixed-preferences", required=True, type=Path)
    parser.add_argument("--mixed-rubrics", required=True, type=Path)
    parser.add_argument("--length-annotations", required=True, type=Path)
    parser.add_argument("--original-targets", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_result(
        args.freeze,
        args.mixed_preferences,
        args.mixed_rubrics,
        args.length_annotations,
        args.original_targets,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
