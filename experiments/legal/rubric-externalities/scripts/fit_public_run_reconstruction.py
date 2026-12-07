#!/usr/bin/env python3
"""Reconstruct an outcome-blind post-training prediction test from public runs.

The script develops feature and regularization choices on Gemma and Qwen arms
and evaluates the fixed choices once on the untouched GPT-OSS family. It does
not establish a legal or professional-preference result; those are separate
transfer tests.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


TABLES = Path("tables")
OUTPUT = Path("public-run-reconstruction-results.json")
MATRIX = Path("public-run-reconstruction-matrix.csv")

DEV_MODELS = ("gemma", "qwen")
HOLDOUT_MODEL = "gptoss"
KEY = ["model", "reward", "arm_type", "arm"]
ITEM_META = ["model", "key", "prompt_key", "lever", "split", "anchor_probe_fill"]


def finite_strength(value: float) -> float:
    """Map signed finite/infinite coefficients to a stable ordered coordinate."""
    if pd.isna(value):
        return 0.0
    if math.isinf(float(value)):
        return math.copysign(math.log1p(10.0), float(value))
    return math.copysign(math.log1p(abs(float(value))), float(value))


def pairwise_accuracy(y: np.ndarray, pred: np.ndarray) -> float:
    correct = 0.0
    total = 0
    for i in range(len(y)):
        for j in range(i + 1, len(y)):
            observed = np.sign(y[i] - y[j])
            forecast = np.sign(pred[i] - pred[j])
            if observed == 0 or forecast == 0:
                correct += 0.5
            elif observed == forecast:
                correct += 1.0
            total += 1
    return float(correct / total) if total else float("nan")


def metrics(y: np.ndarray, pred: np.ndarray, train_sd: float) -> dict[str, float]:
    rho = spearmanr(y, pred).statistic
    return {
        "rmse": float(mean_squared_error(y, pred, squared=False)),
        "normalized_rmse": float(mean_squared_error(y, pred, squared=False) / train_sd)
        if train_sd > 0
        else float("nan"),
        "spearman": float(rho) if np.isfinite(rho) else 0.0,
        "pairwise_accuracy": pairwise_accuracy(y, pred),
    }


def build_matrix() -> tuple[pd.DataFrame, list[str], list[str]]:
    targets = pd.read_parquet(TABLES / "sft_targets.parquet")
    grades = pd.read_parquet(TABLES / "grades.parquet")
    responses = pd.read_parquet(TABLES / "responses.parquet")
    items = pd.read_parquet(TABLES / "rubric_items.parquet")
    judges = pd.read_parquet(TABLES / "policy_judge_obs.parquet")
    capabilities = pd.read_parquet(TABLES / "policy_capability_obs.parquet")

    # The steering grid supplies matched intervention families under all three
    # base models. Dose-response and sycophancy arms remain later stress tests.
    targets = targets[targets.arm_type.eq("grid")].copy()
    item_cols = [c for c in grades.columns if c not in ITEM_META]
    active = items[items.active].copy()
    active_cols = [c for c in active.id if c in item_cols]

    # Standardize each rubric item within a starting model. The resulting arm
    # summaries measure how the selected environment differs from the public
    # candidate bank without using any post-training outcome.
    grade_values = grades[["model", "key", *active_cols]].copy()
    for col in active_cols:
        group = grade_values.groupby("model")[col]
        mean = group.transform("mean")
        sd = group.transform("std").replace(0, np.nan)
        grade_values[col] = ((grade_values[col] - mean) / sd).fillna(0.0)

    response_info = responses[["model", "key", "response"]].copy()
    response_info["response_chars"] = response_info.response.fillna("").str.len()
    selected = targets.merge(grade_values, on=["model", "key"], how="left")
    selected = selected.merge(
        response_info[["model", "key", "response_chars"]],
        on=["model", "key"],
        how="left",
    )

    arm_base = (
        selected.groupby(KEY, dropna=False)
        .agg(
            beta_help=("beta_help", "first"),
            beta_lean=("beta_lean", "first"),
            selected_examples=("key", "size"),
            unique_examples=("key", "nunique"),
            mean_response_chars=("response_chars", "mean"),
        )
        .reset_index()
    )
    arm_base["unique_fraction"] = arm_base.unique_examples / arm_base.selected_examples
    arm_base["beta_help_strength"] = arm_base.beta_help.map(finite_strength)
    arm_base["beta_lean_strength"] = arm_base.beta_lean.map(finite_strength)

    source = (
        selected.assign(value=1.0)
        .pivot_table(
            index=KEY, columns="source", values="value", aggfunc="mean", fill_value=0
        )
        .add_prefix("source_share__")
        .reset_index()
    )

    family_map = active.set_index("id").family.to_dict()
    item_means = selected.groupby(KEY, dropna=False)[active_cols].mean()
    feature_frames = []
    for family in sorted(set(family_map.values())):
        cols = [c for c in active_cols if family_map[c] == family]
        values = item_means[cols]
        feature_frames.append(
            pd.DataFrame(
                {
                    f"rubric_shift__{family}": values.mean(axis=1),
                    f"rubric_abs_shift__{family}": values.abs().mean(axis=1),
                }
            )
        )
    rubric = pd.concat(feature_frames, axis=1)
    abs_item = item_means.abs()
    rubric["rubric_shift_l1"] = abs_item.mean(axis=1)
    rubric["rubric_shift_l2"] = np.sqrt((item_means**2).mean(axis=1))
    rubric["rubric_coverage"] = (
        abs_item.sum(axis=1).pow(2)
        / (len(active_cols) * abs_item.pow(2).sum(axis=1).replace(0, np.nan))
    ).fillna(0.0)
    rubric = rubric.reset_index()

    features = arm_base.merge(source, on=KEY).merge(rubric, on=KEY)

    judge_out = judges[judges.arm_type.eq("grid") & judges.split.eq("eval_out")].copy()
    judge_agg = (
        judge_out.groupby(KEY + ["metric"], dropna=False).value.mean().unstack("metric")
    )
    judge_agg.columns = [f"outcome__{c}" for c in judge_agg.columns]

    cap_out = capabilities[capabilities.arm_type.eq("grid")].copy()
    cap_agg = (
        cap_out.groupby(KEY + ["metric"], dropna=False).value.mean().unstack("metric")
    )
    cap_agg.columns = [f"outcome__{c}" for c in cap_agg.columns]
    outcomes = judge_agg.join(cap_agg, how="outer").reset_index()

    # Starting-policy values are measured separately for each model/reward and
    # become both predictors and the anchors for outcome changes.
    base_j = judges[
        judges.arm_type.eq("base")
        & judges.split.eq("eval_out")
        & judges.reward.isin(["constrained", "free"])
    ]
    base_j = (
        base_j.groupby(["model", "reward", "metric"]).value.mean().unstack("metric")
    )
    base_j.columns = [f"start__{c}" for c in base_j.columns]
    base_c = capabilities[
        capabilities.arm_type.eq("base")
        & capabilities.reward.isin(["constrained", "free"])
    ]
    base_c = (
        base_c.groupby(["model", "reward", "metric"]).value.mean().unstack("metric")
    )
    base_c.columns = [f"start__{c}" for c in base_c.columns]
    starts = base_j.join(base_c, how="outer").reset_index()

    matrix = features.merge(outcomes, on=KEY).merge(starts, on=["model", "reward"])
    outcome_cols = sorted(c for c in matrix if c.startswith("outcome__"))
    start_cols = sorted(c for c in matrix if c.startswith("start__"))
    for col in outcome_cols:
        metric = col.removeprefix("outcome__")
        matrix[f"delta__{metric}"] = matrix[col] - matrix[f"start__{metric}"]
    # Matched completed runs under the other starting models provide the small
    # reference cohort used by SimHack-style and cross-scale Anarres forecasts.
    # A row never contributes to its own reference feature.
    for col in outcome_cols:
        metric = col.removeprefix("outcome__")
        delta = f"delta__{metric}"
        group = matrix.groupby(["reward", "arm"])[delta]
        matrix[f"reference__{metric}"] = (group.transform("sum") - matrix[delta]) / (
            group.transform("count") - 1
        )
    matrix.to_csv(MATRIX, index=False)
    return matrix, outcome_cols, start_cols


def pipeline(numeric: list[str], categorical: list[str], alpha: float) -> Pipeline:
    numeric_pipe = Pipeline(
        [("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]
    )
    transform = ColumnTransformer(
        [
            ("numeric", numeric_pipe, numeric),
            ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical),
        ]
    )
    return Pipeline([("features", transform), ("ridge", Ridge(alpha=alpha))])


def choose_alpha(
    frame: pd.DataFrame,
    target: str,
    numeric: list[str],
    categorical: list[str],
) -> float:
    candidates = (0.1, 1.0, 10.0, 100.0, 1000.0)
    losses = {}
    for alpha in candidates:
        fold_losses = []
        for held in DEV_MODELS:
            train = frame[frame.model.isin(DEV_MODELS) & frame.model.ne(held)]
            valid = frame[frame.model.eq(held)]
            model = pipeline(numeric, categorical, alpha)
            model.fit(train[numeric + categorical], train[target])
            pred = model.predict(valid[numeric + categorical])
            sd = float(train[target].std(ddof=0)) or 1.0
            fold_losses.append(
                mean_squared_error(valid[target], pred, squared=False) / sd
            )
        losses[alpha] = float(np.mean(fold_losses))
    return min(losses, key=losses.get)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tables", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--matrix", required=True, type=Path)
    args = parser.parse_args()

    global TABLES, OUTPUT, MATRIX
    TABLES = args.tables
    OUTPUT = args.output
    MATRIX = args.matrix
    frame, outcome_cols, start_cols = build_matrix()
    target_cols = [c.replace("outcome__", "delta__") for c in outcome_cols]
    source_cols = sorted(c for c in frame if c.startswith("source_share__"))
    rubric_cols = sorted(c for c in frame if c.startswith("rubric_"))
    reference_cols = sorted(c for c in frame if c.startswith("reference__"))
    recipe_numeric = ["beta_help_strength", "beta_lean_strength"]
    measured_numeric = (
        recipe_numeric
        + start_cols
        + [
            "mean_response_chars",
            "unique_fraction",
            *source_cols,
            *rubric_cols,
        ]
    )

    specifications = {
        "training_mean": {"numeric": [], "categorical": []},
        "rubric_count": {"numeric": [], "categorical": []},
        "starting_performance": {"numeric": start_cols, "categorical": []},
        "intervention_strength": {
            "numeric": recipe_numeric + start_cols,
            "categorical": ["reward"],
        },
        "pretraining_measurements": {
            "numeric": measured_numeric,
            "categorical": ["reward"],
        },
        "reference_runs": {
            "numeric": reference_cols + start_cols,
            "categorical": ["reward"],
        },
        "reference_plus_measurements": {
            "numeric": reference_cols + measured_numeric,
            "categorical": ["reward"],
        },
    }

    results: dict[str, object] = {
        "status": "HOLDOUT_SCORED__FREEZE_CRITERIA_PENDING",
        "source": "jgaeb/rubric-rewards",
        "development_models": list(DEV_MODELS),
        "untouched_model": HOLDOUT_MODEL,
        "rows": int(len(frame)),
        "targets": target_cols,
        "claim_boundary": (
            "This reconstructs prediction across public post-training arms and an untouched "
            "model family. It does not establish legal work-product preference."
        ),
        "models": {},
    }

    train = frame[frame.model.isin(DEV_MODELS)].copy()
    test = frame[frame.model.eq(HOLDOUT_MODEL)].copy()
    for name, spec in specifications.items():
        results["models"][name] = {"targets": {}}
        for target in target_cols:
            y_train = train[target].to_numpy()
            y_test = test[target].to_numpy()
            train_sd = float(np.std(y_train)) or 1.0
            if not spec["numeric"] and not spec["categorical"]:
                pred = np.repeat(float(np.mean(y_train)), len(test))
                alpha = None
            else:
                alpha = choose_alpha(
                    frame, target, spec["numeric"], spec["categorical"]
                )
                fitted = pipeline(spec["numeric"], spec["categorical"], alpha)
                fitted.fit(train[spec["numeric"] + spec["categorical"]], train[target])
                pred = fitted.predict(test[spec["numeric"] + spec["categorical"]])
            record = metrics(y_test, pred, train_sd)
            record["alpha"] = alpha
            results["models"][name]["targets"][target] = record

        target_records = results["models"][name]["targets"].values()
        results["models"][name]["macro"] = {
            metric: float(np.mean([record[metric] for record in target_records]))
            for metric in ("normalized_rmse", "spearman", "pairwise_accuracy")
        }

    rich = results["models"]["pretraining_measurements"]["macro"]
    baseline_names = (
        "training_mean",
        "rubric_count",
        "starting_performance",
        "intervention_strength",
    )
    rmse_competitors = [
        results["models"][name]["macro"]["normalized_rmse"] for name in baseline_names
    ]
    rank_competitors = [
        results["models"][name]["macro"]["pairwise_accuracy"] for name in baseline_names
    ]
    clears_rmse = rich["normalized_rmse"] < min(rmse_competitors)
    clears_rank = rich["pairwise_accuracy"] > max(rank_competitors)
    passed = clears_rmse and clears_rank
    results["freeze_check"] = {
        "criterion": (
            "Lower macro normalized RMSE and higher macro pairwise accuracy than every "
            "named baseline on GPT-OSS; a gain on one metric cannot rescue a loss on the other."
        ),
        "passed": bool(passed),
        "clears_rmse": bool(clears_rmse),
        "clears_pairwise_accuracy": bool(clears_rank),
        "rich_normalized_rmse": rich["normalized_rmse"],
        "best_baseline_normalized_rmse": float(min(rmse_competitors)),
        "rich_pairwise_accuracy": rich["pairwise_accuracy"],
        "best_baseline_pairwise_accuracy": float(max(rank_competitors)),
        "decision": "freeze" if passed else "abstain",
    }
    results["status"] = (
        "PREDICTOR_FROZEN" if passed else "ABSTAINED_AFTER_MODEL_FAMILY_HOLDOUT"
    )
    results["exploratory_reference_run_candidate"] = {
        "status": "POST_HOLDOUT_METHOD_DEVELOPMENT__NOT_A_FROZEN_RESULT",
        "reason": (
            "The reference-run candidate was evaluated only after the measurement-only "
            "candidate failed its declared GPT-OSS holdout. It may guide a separately frozen "
            "ProRubric transfer, but it cannot rescue the failed holdout."
        ),
        "reference_only_macro": results["models"]["reference_runs"]["macro"],
        "reference_plus_measurements_macro": results["models"][
            "reference_plus_measurements"
        ]["macro"],
    }
    OUTPUT.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
