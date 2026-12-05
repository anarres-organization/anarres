#!/usr/bin/env python3
"""Freeze the primary judge and holdout rule from development evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--development-run", type=Path, required=True)
    parser.add_argument("--development-score", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    run = json.loads(args.development_run.read_text())
    score = json.loads(args.development_score.read_text())
    if run.get("status") != "COMPLETE" or score.get("split") != "development":
        raise ValueError("a complete development run and score are required")

    eligible = []
    for model, result in score["models"].items():
        aggregate = result["aggregate"]
        kappa = aggregate["chance_corrected_attorney_agreement"]
        if kappa["task_bootstrap_95_interval"][0] > 0:
            eligible.append((model, result))
    if not eligible:
        raise ValueError("no candidate has a positive task-bootstrap kappa lower bound")

    eligible.sort(
        key=lambda item: (
            -item[1]["repeat_consistency"]["task_bootstrap_95_interval"][0],
            -item[1]["left_right_order_consistency"]["task_bootstrap_95_interval"][0],
            -item[1]["aggregate"]["chance_corrected_attorney_agreement"]["cohen_kappa"],
            item[0],
        )
    )
    primary = eligible[0][0]
    models = run["models"]
    artifact = {
        "artifact": "JUDGMENTBENCH_JUDGE_PROTOCOL_FREEZE_V1",
        "status": "JUDGES_FROZEN__HOLDOUT_UNLOCKED",
        "primary_model": primary,
        "holdout_models": models,
        "secondary_models": [model for model in models if model != primary],
        "selection_rule": (
            "Require a positive lower bound on task-bootstrap Cohen's kappa in development, "
            "then rank eligible models by the lower bounds on repeat and left-right consistency, "
            "followed by observed kappa and model name."
        ),
        "holdout_rule": (
            "The primary model is fixed before holdout inference. Secondary-model results are "
            "sensitivities and cannot replace the primary based on held-out attorney labels."
        ),
        "aggregation": (
            "For each comparison, take a strict majority over two repeats in each of two answer "
            "orders. A 2-2 split remains unresolved."
        ),
        "direct_human_gate": (
            "Task-held-out transfer does not replace direct human review of the LAB endpoint. "
            "The primary LAB finding must also hold on the frozen direct-human subset."
        ),
        "repetitions": run["repetitions"],
        "presentation_orders": run["presentation_orders"],
        "prompt_sha256": run["prompt_sha256"],
        "input_sha256": run["input_sha256"],
        "development": {
            model: {
                "repeat_consistency": value["repeat_consistency"],
                "left_right_order_consistency": value["left_right_order_consistency"],
                "aggregate": value["aggregate"],
            }
            for model, value in score["models"].items()
        },
        "source_sha256": {
            "development_run": sha256(args.development_run),
            "development_score": sha256(args.development_score),
        },
    }
    args.output.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
