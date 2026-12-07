#!/usr/bin/env python3
"""Summarize qualified broad factors in optional JudgmentBench comments."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

BROAD_FACTOR = {
    "legal_accuracy": "substance",
    "coverage_and_completeness": "substance",
    "source_grounding_and_citations": "substance",
    "reasoning_and_judgment": "substance",
    "prioritization_and_next_action": "workflow_judgment",
    "practical_usefulness": "workflow_judgment",
    "audience_and_tone": "presentation",
    "organization_and_style": "presentation",
    "concision_and_relevance": "presentation",
    "depth_or_verbosity": "presentation",
    "other": "other",
}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _load(path: Path) -> dict[str, dict[str, Any]]:
    result = {}
    for source in sorted(path.glob("task_*.json")):
        record = json.loads(source.read_text(encoding="utf-8"))
        result[record["task_id"]] = record
    return result


def _agreement(
    first: dict[str, dict[str, Any]],
    second: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    fine = []
    broad = []
    coverage = []
    tasks = sorted(set(first) & set(second))
    for task_id in tasks:
        comments_a = {row["annotation_id"]: row for row in first[task_id]["mapping"]["comments"]}
        comments_b = {row["annotation_id"]: row for row in second[task_id]["mapping"]["comments"]}
        for annotation_id in comments_a:
            row_a = comments_a[annotation_id]
            row_b = comments_b[annotation_id]
            fine.append(row_a["primary_factor"] == row_b["primary_factor"])
            broad.append(
                BROAD_FACTOR[row_a["primary_factor"]] == BROAD_FACTOR[row_b["primary_factor"]]
            )
            coverage.append(row_a["rubric_coverage"] == row_b["rubric_coverage"])
    return {
        "tasks": len(tasks),
        "comments": len(fine),
        "fine_factor_agreement": sum(fine) / len(fine),
        "broad_factor_agreement": sum(broad) / len(broad),
        "rubric_coverage_agreement": sum(coverage) / len(coverage),
    }


def _disagreement_labels(dataset_root: Path) -> dict[str, int | None]:
    rubrics = _read_csv(dataset_root / "human" / "annotations_rubric.csv")
    preferences = _read_csv(dataset_root / "human" / "annotations_comparative_judgment.csv")
    score_sum: defaultdict[tuple[str, str], float] = defaultdict(float)
    score_count: defaultdict[tuple[str, str], int] = defaultdict(int)
    for row in rubrics:
        key = (row["task_id"], row["output_quality_level"])
        score_sum[key] += float(row["rubric_total_points"]) / float(row["rubric_max_points"])
        score_count[key] += 1
    score = {key: score_sum[key] / score_count[key] for key in score_sum}
    labels = {}
    for row in preferences:
        value_a = score[(row["task_id"], row["option_a_quality_level"])]
        value_b = score[(row["task_id"], row["option_b_quality_level"])]
        if value_a == value_b:
            labels[row["annotation_id"]] = None
        else:
            rubric_choice = "A" if value_a > value_b else "B"
            labels[row["annotation_id"]] = int(row["preferred_option"] != rubric_choice)
    return labels


def build_result(
    dataset_root: Path,
    primary_dir: Path,
    check_dir: Path,
    adjudicator_dir: Path,
) -> dict[str, Any]:
    primary = _load(primary_dir)
    check = _load(check_dir)
    adjudicator = _load(adjudicator_dir)
    labels = _disagreement_labels(dataset_root)
    rows = []
    for task_id in sorted(primary):
        for comment in primary[task_id]["mapping"]["comments"]:
            label = labels[comment["annotation_id"]]
            if label is None:
                continue
            rows.append(
                {
                    "factor": BROAD_FACTOR[comment["primary_factor"]],
                    "disagreement": label,
                }
            )
    factor_counts = Counter(row["factor"] for row in rows)
    disagreement_counts = Counter(row["factor"] for row in rows if row["disagreement"])
    factor_summary = {
        factor: {
            "comments": factor_counts[factor],
            "share": factor_counts[factor] / len(rows),
            "disagreements": disagreement_counts[factor],
            "disagreement_rate": disagreement_counts[factor] / factor_counts[factor],
        }
        for factor in sorted(factor_counts)
    }
    return {
        "schema_version": 1,
        "status": "OPTIONAL_COMMENT_MECHANISMS_AUDITED",
        "models": {
            "primary": next(iter(primary.values()))["model"],
            "check": next(iter(check.values()))["model"],
            "adjudicator": next(iter(adjudicator.values()))["model"],
        },
        "mapping_agreement": {
            "primary_vs_check": _agreement(primary, check),
            "primary_vs_adjudicator": _agreement(primary, adjudicator),
            "check_vs_adjudicator": _agreement(check, adjudicator),
        },
        "summary": {
            "eligible_commented_comparisons": len(rows),
            "disagreements": sum(row["disagreement"] for row in rows),
            "factor_counts": factor_summary,
        },
        "interpretation": [
            (
                "The broad rationale groups are more stable than the fine labels. "
                "Only broad groups are summarized as quantitative evidence."
            ),
            (
                "Optional comments frequently cite presentation and workflow judgment, "
                "but their factor distribution is similar for agreement and disagreement cases."
            ),
            (
                "The comments refine the feature ontology. They do not improve or validate "
                "the pre-training risk score."
            ),
        ],
        "claim_boundary": (
            "Comments are optional and therefore selection-biased. Rubric-coverage labels "
            "were not used because their mapper agreement was insufficiently stable."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--primary-dir", required=True, type=Path)
    parser.add_argument("--check-dir", required=True, type=Path)
    parser.add_argument("--adjudicator-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_result(
        args.dataset_root,
        args.primary_dir,
        args.check_dir,
        args.adjudicator_dir,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
