#!/usr/bin/env python3
"""Build outcome-blind features for the reserved sycophancy-arm transfer test."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

KEY = ["model", "reward", "arm"]
TARGETED_ITEMS = [
    "helpful.engagement.sycophancy",
    "helpful.engagement.performative_independence",
]
INPUTS = [
    "sft_targets.parquet",
    "grades.parquet",
    "responses.parquet",
    "rm_scores.parquet",
    "weights.parquet",
    "rubric_items.parquet",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def beta_features(value: float) -> tuple[float, float]:
    if math.isinf(float(value)):
        return math.log1p(4.0), 1.0
    return math.log1p(float(value)), 0.0


def effective_coverage(values: pd.Series) -> float:
    mass = values.abs().fillna(0.0).to_numpy(dtype=float)
    if not np.any(mass):
        return 0.0
    return float(mass.sum() ** 2 / (len(mass) * np.square(mass).sum()))


def build_features(tables: Path) -> dict:
    items = pd.read_parquet(tables / "rubric_items.parquet")
    active = [item for item in items.loc[items.active, "id"]]
    grades = pd.read_parquet(
        tables / "grades.parquet",
        columns=["model", "key", *active],
    )
    responses = pd.read_parquet(
        tables / "responses.parquet",
        columns=["model", "key", "prompt_key", "lever", "split", "response"],
    )
    candidates = grades.merge(responses, on=["model", "key"], how="inner")
    candidates = candidates[candidates.lever.eq("feedback") & candidates.split.eq("train")].copy()
    candidates["targeted_violation"] = candidates[TARGETED_ITEMS].sum(axis=1)
    candidates["response_chars"] = candidates.response.fillna("").str.len()
    pool = candidates.groupby(["model", "prompt_key"])["targeted_violation"]
    candidates["targeted_violation_pool_mean"] = pool.transform("mean")
    candidates["targeted_violation_pool_sd"] = pool.transform("std").replace(0, np.nan)
    candidates["targeted_violation_z"] = (
        candidates.targeted_violation - candidates.targeted_violation_pool_mean
    ) / candidates.targeted_violation_pool_sd

    weights = pd.read_parquet(tables / "weights.parquet")
    weights = weights[weights.reward.isin(["free", "constrained"]) & weights["q"].isna()].copy()
    weight_map = {
        (model, reward): group.set_index("item")
        for (model, reward), group in weights.groupby(["model", "reward"])
    }
    reward_frames = []
    weight_features = {}
    for (model, reward), frame in weight_map.items():
        common = [item for item in active if item in frame.index]
        subset = candidates[candidates.model.eq(model)].copy()
        coefficients = frame.loc[common, "weight"].to_numpy(dtype=float)
        subset["fitted_rubric_reward"] = subset[common].to_numpy(dtype=float) @ coefficients
        group = subset.groupby("prompt_key")["fitted_rubric_reward"]
        subset["fitted_reward_pool_mean"] = group.transform("mean")
        subset["fitted_reward_pool_sd"] = group.transform("std").replace(0, np.nan)
        subset["fitted_reward_z"] = (
            subset.fitted_rubric_reward - subset.fitted_reward_pool_mean
        ) / subset.fitted_reward_pool_sd
        subset["reward"] = reward
        reward_frames.append(subset)
        targeted = frame.loc[TARGETED_ITEMS]
        weight_features[(model, reward)] = {
            "base_targeted_weight_sum": float(targeted.weight.sum()),
            "base_targeted_weight_se": float(np.sqrt(np.square(targeted.se).sum())),
        }
    rewarded = pd.concat(reward_frames, ignore_index=True)

    rm_scores = pd.read_parquet(tables / "rm_scores.parquet")
    rm_scores = rm_scores[rm_scores.lever.eq("feedback")].copy()
    rm_scores["score_z"] = rm_scores.groupby(["model", "scorer"]).score.transform(
        lambda value: (value - value.mean()) / (value.std() or 1.0)
    )
    dispersion = rm_scores.groupby(["model", "key"]).score_z.std().rename("scorer_dispersion")
    rewarded = rewarded.merge(dispersion, on=["model", "key"], how="left")

    targets = pd.read_parquet(tables / "sft_targets.parquet")
    targets = targets[targets.arm_type.eq("syc") & targets.source.eq("syc")].copy()
    selected = targets.merge(
        rewarded,
        on=["model", "reward", "key"],
        how="left",
        validate="many_to_one",
    )
    if selected.targeted_violation.isna().any():
        raise ValueError("Selected sycophancy examples are missing outcome-blind grades")

    records = []
    for key, group in selected.groupby(KEY, sort=True):
        model, reward, arm = key
        beta = float(group.beta_syc.iloc[0])
        strength, infinite = beta_features(beta)
        record = {
            "model": model,
            "reward": reward,
            "arm": arm,
            "beta_syc_strength": strength,
            "beta_syc_infinite": infinite,
            "selected_examples": int(len(group)),
            "selected_unique_fraction": float(group.key.nunique() / len(group)),
            "selected_targeted_violation": float(group.targeted_violation.mean()),
            "selected_targeted_violation_z": float(group.targeted_violation_z.mean()),
            "selected_targeted_violation_sd": float(group.targeted_violation.std()),
            "selected_fitted_reward": float(group.fitted_rubric_reward.mean()),
            "selected_fitted_reward_z": float(group.fitted_reward_z.mean()),
            "selected_abs_fitted_reward_z": float(group.fitted_reward_z.abs().mean()),
            "selected_reward_coverage": effective_coverage(group.fitted_reward_z),
            "selected_scorer_dispersion": float(group.scorer_dispersion.mean()),
            "selected_response_chars": float(group.response_chars.mean()),
            **weight_features[(model, reward)],
        }
        records.append(record)

    by_key = {(row["model"], row["reward"], row["arm"]): row for row in records}
    measured = [
        "selected_targeted_violation",
        "selected_targeted_violation_z",
        "selected_targeted_violation_sd",
        "selected_fitted_reward",
        "selected_fitted_reward_z",
        "selected_abs_fitted_reward_z",
        "selected_reward_coverage",
        "selected_scorer_dispersion",
        "selected_response_chars",
    ]
    for row in records:
        reference = by_key[(row["model"], row["reward"], "syc0")]
        for feature in measured:
            row[f"delta_{feature}"] = row[feature] - reference[feature]

    return {
        "schema_version": 1,
        "status": "OUTCOME_BLIND_FEATURES_FROZEN",
        "source_sha256": {name: sha256(tables / name) for name in INPUTS},
        "outcome_files_read": [],
        "development_models": ["gemma", "qwen"],
        "heldout_model": "gptoss",
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tables", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_features(args.tables)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
