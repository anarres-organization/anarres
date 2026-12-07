#!/usr/bin/env python3
"""Audit where attorney preference and task-level rubric ordering disagree."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    events = sum(row["disagreement"] for row in rows)
    return {
        "comparisons": len(rows),
        "disagreements": events,
        "disagreement_rate": events / len(rows) if rows else None,
        "attorneys": len({row["annotator_id"] for row in rows}),
        "tasks": len({row["task_id"] for row in rows}),
    }


def _group(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[key])].append(row)
    return {name: _summary(group_rows) for name, group_rows in sorted(groups.items())}


def _task_bootstrap(rows: list[dict[str, Any]], samples: int = 2000) -> list[float]:
    by_task: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_task[row["task_id"]].append(row)
    tasks = sorted(by_task)
    rng = np.random.default_rng(20261208)
    rates = []
    for _ in range(samples):
        selected = rng.choice(tasks, size=len(tasks), replace=True)
        sampled = [row for task_id in selected for row in by_task[task_id]]
        rates.append(_summary(sampled)["disagreement_rate"])
    return [float(np.quantile(rates, 0.025)), float(np.quantile(rates, 0.975))]


def build_audit(dataset_root: Path) -> dict[str, Any]:
    preferences = _read_csv(dataset_root / "human" / "annotations_comparative_judgment.csv")
    rubrics = _read_csv(dataset_root / "human" / "annotations_rubric.csv")
    annotators = {
        row["annotator_id"]: row for row in _read_csv(dataset_root / "human" / "annotators.csv")
    }
    score_sum: defaultdict[tuple[str, str], float] = defaultdict(float)
    score_count: defaultdict[tuple[str, str], int] = defaultdict(int)
    for row in rubrics:
        key = (row["task_id"], row["output_quality_level"])
        score_sum[key] += float(row["rubric_total_points"]) / float(row["rubric_max_points"])
        score_count[key] += 1
    means = {key: score_sum[key] / score_count[key] for key in score_sum}

    rows = []
    for row in preferences:
        task_id = row["task_id"]
        score_a = means[(task_id, row["option_a_quality_level"])]
        score_b = means[(task_id, row["option_b_quality_level"])]
        if score_a == score_b:
            continue
        rubric_choice = "A" if score_a > score_b else "B"
        metadata = annotators[row["annotator_id"]]
        pair_type = "/".join(
            sorted(
                [row["option_a_quality_level"], row["option_b_quality_level"]],
                key={"intermediate": 1, "good": 2, "excellent": 3}.get,
            )
        )
        experience = metadata["years_experience"].strip() or "Not reported"
        rows.append(
            {
                "task_id": task_id,
                "annotator_id": row["annotator_id"],
                "disagreement": int(row["preferred_option"] != rubric_choice),
                "pair_type": pair_type,
                "title": metadata["title"] or "Not reported",
                "organization_type": metadata["organization_type"] or "Not reported",
                "experience_group": experience,
            }
        )

    overall = _summary(rows)
    overall["complete_task_bootstrap_95pct"] = _task_bootstrap(rows)
    return {
        "schema_version": 1,
        "status": "ATTORNEY_DISAGREEMENT_AUDIT_COMPLETE",
        "overall": overall,
        "by_quality_pair": _group(rows, "pair_type"),
        "by_title": _group(rows, "title"),
        "by_organization_type": _group(rows, "organization_type"),
        "by_experience_group": _group(rows, "experience_group"),
        "claim_boundary": (
            "Groups are descriptive and reuse the primary task-level rubric ordering. "
            "Repeated judgments remain nested within attorneys and tasks, group sizes "
            "differ, and no group comparison is a causal effect."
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
