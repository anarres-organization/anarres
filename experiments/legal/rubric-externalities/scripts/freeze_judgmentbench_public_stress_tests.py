#!/usr/bin/env python3
"""Freeze task rankings before scoring released JudgmentBench stress tests."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_freeze(
    model_path: Path,
    mixed_preferences_path: Path,
    mixed_rubrics_path: Path,
    length_annotations_path: Path,
) -> dict[str, object]:
    model = json.loads(model_path.read_text(encoding="utf-8"))
    predictions = [
        {
            "task_id": row["task_id"],
            "richer_primary_rank_score": row["richer_primary_rank_score"],
        }
        for row in model["task_predictions"]
    ]
    return {
        "schema_version": 1,
        "status": "PUBLIC_STRESS_TEST_TASK_RANKING_FROZEN",
        "source_model_sha256": _sha256(model_path),
        "source_outcome_sha256": {
            "mixed_preferences": _sha256(mixed_preferences_path),
            "mixed_rubrics": _sha256(mixed_rubrics_path),
            "length_annotations": _sha256(length_annotations_path),
        },
        "frozen_task_rankings": predictions,
        "pre_freeze_exposure": [
            (
                "The public source already existed, so this is an outcome-uninspected "
                "stress-test freeze rather than a prospective experiment."
            ),
            (
                "The length-follow-up README aggregate and table dimensions were known "
                "before freezing; task-level outcomes were not scored."
            ),
            (
                "The mixed-quality README, table dimensions, model identity, and the "
                "first three task_001 rows were inspected before freezing; aggregate "
                "and task-level outcomes were not scored."
            ),
        ],
        "claim_boundary": (
            "The frozen ranking was developed on the original JudgmentBench release. "
            "The mixed-quality test uses model judgments rather than attorneys. The "
            "length intervention uses returning attorneys but does not recollect rubric "
            "scores. Neither stress test is a new post-training intervention."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--mixed-preferences", required=True, type=Path)
    parser.add_argument("--mixed-rubrics", required=True, type=Path)
    parser.add_argument("--length-annotations", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_freeze(
        args.model,
        args.mixed_preferences,
        args.mixed_rubrics,
        args.length_annotations,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
