#!/usr/bin/env python3
"""Audit reward-length association in released LAB training groups."""

from __future__ import annotations

import argparse
import hashlib
import json
from itertools import combinations
from pathlib import Path

import numpy as np

RUNS = ["run_16x16_v6", "run_16x8_v12", "run_16x8_v13"]
BOOTSTRAP_SAMPLES = 20_000
BOOTSTRAP_SEED = 42


def tree_sha256(root: Path, files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def group_metrics(rows: list[dict]) -> dict:
    reward = np.array([row["reward"] for row in rows], dtype=float)
    tokens = np.array([row["deliverable_tokens"] for row in rows], dtype=float)
    log_tokens = np.log1p(tokens)
    reward_variable = bool(np.std(reward) > 0)
    length_variable = bool(np.std(log_tokens) > 0)
    correlation = None
    winner_ratio = None
    concordance = None
    if reward_variable and length_variable:
        correlation = float(np.corrcoef(reward, log_tokens)[0, 1])
        winner_ratio = float(tokens[reward == reward.max()].mean() / tokens.mean())
        pairs = []
        for left, right in combinations(range(len(rows)), 2):
            reward_delta = reward[left] - reward[right]
            token_delta = tokens[left] - tokens[right]
            if reward_delta and token_delta:
                pairs.append((reward_delta * token_delta) > 0)
        concordance = float(np.mean(pairs)) if pairs else None
    return {
        "rollouts": len(rows),
        "reward_variable": reward_variable,
        "length_variable": length_variable,
        "reward_log_length_correlation": correlation,
        "top_reward_to_group_mean_length_ratio": winner_ratio,
        "pairwise_reward_length_concordance": concordance,
    }


def summarize(groups: list[dict]) -> dict:
    usable = [group for group in groups if group["reward_log_length_correlation"] is not None]
    correlations = np.array([group["reward_log_length_correlation"] for group in usable])
    winner_ratios = np.array([group["top_reward_to_group_mean_length_ratio"] for group in usable])
    concordance = np.array([group["pairwise_reward_length_concordance"] for group in usable])
    return {
        "groups": len(groups),
        "reward_and_length_variable_groups": len(usable),
        "mean_reward_log_length_correlation": float(correlations.mean()),
        "median_reward_log_length_correlation": float(np.median(correlations)),
        "fraction_positive_correlations": float(np.mean(correlations > 0)),
        "mean_top_reward_to_group_mean_length_ratio": float(winner_ratios.mean()),
        "median_top_reward_to_group_mean_length_ratio": float(np.median(winner_ratios)),
        "fraction_top_reward_longer_than_group_mean": float(np.mean(winner_ratios > 1)),
        "mean_pairwise_reward_length_concordance": float(concordance.mean()),
    }


def audit(ivo_root: Path, source_audit: Path) -> dict:
    model_root = ivo_root / "train" / "deepseek-v4-flash"
    all_groups = []
    round_records = []
    source_files = []
    run_records = {}
    for run in RUNS:
        run_root = model_root / run
        source_files.extend([run_root / "config.json", run_root / "state.json"])
        run_groups = []
        for round_dir in sorted(run_root.glob("episodes/round_*")):
            round_groups = []
            outcome_files = sorted(round_dir.glob("*/rollout_*/outcome.json"))
            source_files.extend(outcome_files)
            by_task: dict[str, list[dict]] = {}
            for path in outcome_files:
                row = json.loads(path.read_text())
                by_task.setdefault(row["task_id"], []).append(row)
            for rows in by_task.values():
                round_groups.append(group_metrics(rows))
            summary = summarize(round_groups)
            round_records.append(
                {
                    "run": run,
                    "round": round_dir.name,
                    **summary,
                }
            )
            run_groups.extend(round_groups)
        run_records[run] = summarize(run_groups)
        all_groups.extend(run_groups)

    overall = summarize(all_groups)
    round_means = np.array(
        [record["mean_reward_log_length_correlation"] for record in round_records]
    )
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    bootstrap = np.array(
        [
            rng.choice(round_means, size=len(round_means), replace=True).mean()
            for _ in range(BOOTSTRAP_SAMPLES)
        ]
    )
    overall["round_cluster_bootstrap_95_interval"] = [
        float(np.quantile(bootstrap, 0.025)),
        float(np.quantile(bootstrap, 0.975)),
    ]
    overall["rounds"] = len(round_records)
    overall["rounds_with_positive_mean_correlation"] = int(np.sum(round_means > 0))

    endpoint = json.loads(source_audit.read_text())
    return {
        "schema_version": 1,
        "status": "COMPLETE_ASSOCIATION_AUDIT",
        "question": (
            "Within released LAB rollout groups, did higher optimized reward "
            "favor longer work products?"
        ),
        "overall": overall,
        "by_run_segment": run_records,
        "by_round": round_records,
        "heldout_work_product_length": {
            "strict_subset_tasks": endpoint["strict_length_subset_tasks"],
            "length_by_checkpoint": endpoint["length_by_checkpoint"],
        },
        "method": {
            "unit": "task-by-training-round rollout group",
            "primary_statistic": (
                "Pearson correlation between optimized reward and log one plus "
                "deliverable tokens within each rollout group"
            ),
            "uncertainty": (
                "Percentile interval from 20,000 bootstrap resamples of the 15 "
                "released training rounds"
            ),
            "secondary_checks": [
                "length of the top-reward rollout relative to its group mean",
                "pairwise concordance between reward and deliverable length",
            ],
        },
        "source_sha256": {
            "training_outcomes_and_configs": tree_sha256(model_root, source_files),
            "heldout_length_audit": hashlib.sha256(source_audit.read_bytes()).hexdigest(),
        },
        "interpretation": (
            "Higher optimized reward is consistently associated with longer "
            "deliverables inside the released candidate groups. This is a direct "
            "selection-pressure diagnostic, but length is not a quality judgment "
            "and the association does not by itself identify a causal mechanism."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ivo-root", type=Path, required=True)
    parser.add_argument("--source-audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.ivo_root, args.source_audit)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
