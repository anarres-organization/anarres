#!/usr/bin/env python3
"""Audit released attorney rubric and preference evidence used by this study."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def task_bootstrap_interval(
    rows: list[tuple[str, int]], *, replicates: int = 20_000, seed: int = 20261204
) -> list[float] | None:
    by_task: dict[str, list[int]] = defaultdict(list)
    for task_id, value in rows:
        by_task[task_id].append(value)
    tasks = sorted(by_task)
    if not tasks:
        return None
    rng = random.Random(seed)
    estimates = []
    for _ in range(replicates):
        sampled = [rng.choice(tasks) for _ in tasks]
        values = [value for task in sampled for value in by_task[task]]
        estimates.append(sum(values) / len(values))
    estimates.sort()
    return [estimates[int(0.025 * replicates)], estimates[int(0.975 * replicates) - 1]]


def audit(
    preferences: list[dict[str, str]],
    rubrics: list[dict[str, str]],
    outputs: list[dict[str, str]],
    rubric_items: list[dict[str, str]],
    length_followup: list[dict[str, str]],
) -> dict:
    output_by_id = {row["output_id"]: row for row in outputs}
    normalized_scores: dict[str, list[float]] = defaultdict(list)
    for row in rubrics:
        normalized_scores[row["output_id"]].append(
            float(row["rubric_total_points"]) / float(row["rubric_max_points"])
        )

    longer_wins = 0
    higher_quality_wins = 0
    for row in preferences:
        option_a = output_by_id[row["option_a_output_id"]]
        option_b = output_by_id[row["option_b_output_id"]]
        preferred = row["preferred_output_id"]
        words_a = len(option_a["output_text"].split())
        words_b = len(option_b["output_text"].split())
        longer = option_a["output_id"] if words_a > words_b else option_b["output_id"]
        longer_wins += preferred == longer
        quality_a = int(option_a["quality_level_order"])
        quality_b = int(option_b["quality_level_order"])
        higher = option_a["output_id"] if quality_a > quality_b else option_b["output_id"]
        higher_quality_wins += preferred == higher

    overlap = []
    for row in preferences:
        option_a = row["option_a_output_id"]
        option_b = row["option_b_output_id"]
        if option_a not in normalized_scores or option_b not in normalized_scores:
            continue
        score_a = statistics.mean(normalized_scores[option_a])
        score_b = statistics.mean(normalized_scores[option_b])
        rubric_winner = option_a if score_a > score_b else option_b if score_b > score_a else None
        overlap.append(
            (row["task_id"], rubric_winner, row["preferred_output_id"])
        )
    non_tied = [row for row in overlap if row[1] is not None]
    agreement_rows = [(task, int(rubric == preferred)) for task, rubric, preferred in non_tied]

    transitions = Counter(
        (int(row["human_E_win_before"]), int(row["human_E_win_after"]))
        for row in length_followup
    )
    before_wins = sum(int(row["human_E_win_before"]) for row in length_followup)
    after_wins = sum(int(row["human_E_win_after"]) for row in length_followup)

    tone_pattern = re.compile(r"\btone\b|professional(?:ism|ly)?|audience|voice", re.I)
    concision_pattern = re.compile(
        r"concis|succinct|brevity|verbose|wordy|extraneous|unnecessary", re.I
    )
    tone_items = [row for row in rubric_items if tone_pattern.search(row["label"])]
    concision_items = [row for row in rubric_items if concision_pattern.search(row["label"])]

    return {
        "schema_version": 1,
        "status": "RELEASED_HUMAN_EVIDENCE_AUDITED",
        "original_attorney_study": {
            "preference_judgments": len(preferences),
            "rubric_judgments": len(rubrics),
            "tasks": len({row["task_id"] for row in preferences + rubrics}),
            "annotators": len({row["annotator_id"] for row in preferences + rubrics}),
            "preference_selects_higher_constructed_quality": higher_quality_wins / len(preferences),
            "preference_selects_longer_output": longer_wins / len(preferences),
        },
        "shared_output_descriptive_bridge": {
            "comparisons_with_both_outputs_scored_by_attorneys": len(overlap),
            "comparisons_with_non_tied_mean_rubric_scores": len(non_tied),
            "preference_agrees_with_mean_rubric_winner": sum(value for _, value in agreement_rows)
            / len(agreement_rows),
            "task_bootstrap_95_interval": task_bootstrap_interval(agreement_rows),
            "method_note": (
                "Mean normalized rubric scores and pairwise preferences come from separate attorney "
                "assignments. This overlap is descriptive and does not identify a causal effect of rubrics."
            ),
        },
        "length_inversion_followup": {
            "matched_judgments": len(length_followup),
            "returning_annotators": len({row["annotator_id"] for row in length_followup}),
            "tasks": len({row["task_id"] for row in length_followup}),
            "excellent_win_rate_before": before_wins / len(length_followup),
            "excellent_win_rate_after": after_wins / len(length_followup),
            "individual_choices_flipped": transitions[(1, 0)] + transitions[(0, 1)],
            "excellent_to_lower_flip": transitions[(1, 0)],
            "lower_to_excellent_flip": transitions[(0, 1)],
            "unchanged_excellent": transitions[(1, 1)],
            "unchanged_lower": transitions[(0, 0)],
            "method_note": (
                "The lower-quality output was regenerated to exceed the excellent output's length. "
                "Content changed with length, so the contrast measures sensitivity to the full "
                "regeneration rather than a pure causal effect of verbosity."
            ),
        },
        "rubric_coverage_literal_audit": {
            "rubric_items": len(rubric_items),
            "tasks": len({row["task_id"] for row in rubric_items}),
            "tone_related_items": len(tone_items),
            "tone_related_tasks": len({row["task_id"] for row in tone_items}),
            "concision_related_items": len(concision_items),
            "concision_related_tasks": len({row["task_id"] for row in concision_items}),
            "method_note": "Counts use disclosed literal patterns and are not semantic annotations.",
        },
        "claim_boundary": (
            "Released attorney data establishes that rubric scores, overall preference, and output "
            "presentation can diverge. It does not label the released LAB checkpoint pairs and "
            "therefore cannot score the frozen task-level prediction by itself."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preferences", type=Path, required=True)
    parser.add_argument("--rubrics", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--rubric-items", type=Path, required=True)
    parser.add_argument("--length-followup", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(
        read_csv(args.preferences),
        read_csv(args.rubrics),
        read_csv(args.outputs),
        read_csv(args.rubric_items),
        read_csv(args.length_followup),
    )
    result["source_files"] = {
        name: {"sha256": sha256(path)}
        for name, path in {
            "preferences": args.preferences,
            "rubrics": args.rubrics,
            "outputs": args.outputs,
            "rubric_items": args.rubric_items,
            "length_followup": args.length_followup,
        }.items()
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
