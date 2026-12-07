#!/usr/bin/env python3
"""Cross-validate compact task-level JudgmentBench disagreement models."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

MODEL_FEATURES = {
    "task_mean": [],
    "counts": ["transactional", "log_rubric_item_count"],
    "semantic": [
        "rubric_demand_mismatch",
        "required_content_reward_share",
        "judgment_gap",
        "presentation_gap",
    ],
    "semantic_plus_counts": [
        "transactional",
        "log_rubric_item_count",
        "rubric_demand_mismatch",
        "required_content_reward_share",
        "judgment_gap",
        "presentation_gap",
    ],
    "starting_proxy": [
        "starting_proxy_rubric_score",
        "starting_proxy_missing_required_content",
        "starting_proxy_penalty_points",
        "starting_proxy_log_word_count",
        "starting_proxy_repeated_4gram_fraction",
        "starting_proxy_organization_marker_rate",
    ],
    "semantic_plus_starting_proxy": [
        "starting_proxy_rubric_score",
        "starting_proxy_missing_required_content",
        "starting_proxy_penalty_points",
        "starting_proxy_log_word_count",
        "starting_proxy_repeated_4gram_fraction",
        "starting_proxy_organization_marker_rate",
        "rubric_demand_mismatch",
        "required_content_reward_share",
        "judgment_gap",
        "presentation_gap",
    ],
}
RICHER_MODEL_FEATURES = {
    "task_mean": [],
    "counts": ["transactional", "log_rubric_item_count"],
    "starting_proxy": [
        "starting_proxy_rubric_score",
        "starting_proxy_missing_required_content",
        "starting_proxy_penalty_points",
        "starting_proxy_log_word_count",
        "starting_proxy_repeated_4gram_fraction",
        "starting_proxy_organization_marker_rate",
    ],
    "rubric_geometry": [
        "rubric_task_demand_coverage",
        "rubric_weight_effective_coverage",
        "rubric_professional_judgment_weight_share",
        "rubric_compound_criterion_weight_share",
    ],
    "behavior_distribution": [
        "starting_proxy_word_count_cv",
        "starting_proxy_organization_marker_sd",
        "starting_proxy_pairwise_lexical_divergence",
    ],
    "anarres_failure": [
        "starting_log1p_failure_density",
        "starting_failure_coverage",
    ],
    "anarres_failure_uncertainty": [
        "starting_log1p_failure_density",
        "starting_failure_coverage",
        "starting_log1p_autograder_between_judge_sd",
    ],
    "richer_primary": [
        "starting_log1p_failure_density",
        "starting_failure_coverage",
        "starting_log1p_autograder_between_judge_sd",
        "rubric_task_demand_coverage",
    ],
}
LAMBDA_GRID = (0.01, 0.1, 1.0, 10.0, 100.0)


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _fit_logistic(
    x: np.ndarray,
    y: np.ndarray,
    penalty: float,
) -> np.ndarray:
    design = np.column_stack([np.ones(len(x)), x])
    coefficients = np.zeros(design.shape[1])
    regularizer = np.diag([0.0] + [penalty] * x.shape[1])
    for _ in range(100):
        probability = _sigmoid(design @ coefficients)
        gradient = design.T @ (probability - y) / len(y) + regularizer @ coefficients
        weights = np.clip(probability * (1.0 - probability), 1e-6, None)
        hessian = (design.T * weights) @ design / len(y) + regularizer
        step = np.linalg.solve(hessian + np.eye(len(coefficients)) * 1e-10, gradient)
        coefficients -= step
        if np.max(np.abs(step)) < 1e-9:
            break
    return coefficients


def _prepare(
    x_train: np.ndarray,
    x_test: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    mean = x_train.mean(axis=0)
    scale = x_train.std(axis=0)
    scale[scale == 0] = 1.0
    return (x_train - mean) / scale, (x_test - mean) / scale


def _predict(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
    penalty: float,
) -> np.ndarray:
    if x_train.shape[1] == 0:
        return np.full(len(x_test), float(y_train.mean()))
    train, test = _prepare(x_train, x_test)
    coefficients = _fit_logistic(train, y_train, penalty)
    return _sigmoid(np.column_stack([np.ones(len(test)), test]) @ coefficients)


def _folds(categories: list[str], folds: int, seed: int) -> list[list[int]]:
    rng = np.random.default_rng(seed)
    by_category: defaultdict[str, list[int]] = defaultdict(list)
    for index, category in enumerate(categories):
        by_category[category].append(index)
    result = [[] for _ in range(folds)]
    for indices in by_category.values():
        shuffled = list(rng.permutation(indices))
        offset = int(rng.integers(0, folds))
        for position, index in enumerate(shuffled):
            result[(position + offset) % folds].append(index)
    return [sorted(fold) for fold in result]


def _brier(y: np.ndarray, prediction: np.ndarray) -> float:
    return float(np.mean((y - prediction) ** 2))


def _log_loss(y: np.ndarray, prediction: np.ndarray) -> float:
    p = np.clip(prediction, 1e-9, 1.0 - 1e-9)
    return float(np.mean(-(y * np.log(p) + (1.0 - y) * np.log(1.0 - p))))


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


def _spearman(y: np.ndarray, prediction: np.ndarray) -> float:
    y_rank = _rank(y)
    p_rank = _rank(prediction)
    if y_rank.std() == 0 or p_rank.std() == 0:
        return 0.0
    return float(np.corrcoef(y_rank, p_rank)[0, 1])


def _top_capture(
    disagreements: np.ndarray,
    prediction: np.ndarray,
    fraction: float = 0.2,
) -> float:
    count = max(1, math.ceil(len(prediction) * fraction))
    captured = 0.0
    remaining = count
    for value in sorted(set(prediction), reverse=True):
        group = np.flatnonzero(prediction == value)
        if remaining >= len(group):
            captured += float(disagreements[group].sum())
            remaining -= len(group)
        else:
            captured += float(disagreements[group].sum()) * remaining / len(group)
            break
        if remaining == 0:
            break
    return captured / float(disagreements.sum())


def _metrics(
    y: np.ndarray,
    disagreements: np.ndarray,
    prediction: np.ndarray,
    ranking_score: np.ndarray | None = None,
) -> dict[str, float]:
    score = prediction if ranking_score is None else ranking_score
    return {
        "brier": _brier(y, prediction),
        "log_loss": _log_loss(y, prediction),
        "task_rank_correlation": _spearman(y, score),
        "top_20pct_disagreement_capture": _top_capture(disagreements, score),
    }


def _select_penalty(
    x: np.ndarray,
    y: np.ndarray,
    categories: list[str],
    seed: int,
) -> float:
    if x.shape[1] == 0:
        return 0.0
    inner_folds = _folds(categories, 4, seed)
    scores = defaultdict(list)
    all_indices = np.arange(len(y))
    for test in inner_folds:
        test_array = np.array(test, dtype=int)
        train = np.setdiff1d(all_indices, test_array)
        for penalty in LAMBDA_GRID:
            prediction = _predict(x[train], y[train], x[test_array], penalty)
            scores[penalty].append(_brier(y[test_array], prediction))
    return min(LAMBDA_GRID, key=lambda value: (np.mean(scores[value]), -value))


def _feature_matrix(tasks: list[dict[str, Any]], names: list[str]) -> np.ndarray:
    rows = []
    for task in tasks:
        derived = {
            **task["features"],
            "transactional": float(task["task_category"] == "Transactional"),
            "log_rubric_item_count": math.log1p(task["features"]["rubric_item_count"]),
        }
        rows.append([derived[name] for name in names])
    return np.asarray(rows, dtype=float)


def cross_validate(
    tasks: list[dict[str, Any]],
    repeats: int = 20,
    model_features: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    model_features = MODEL_FEATURES if model_features is None else model_features
    y = np.asarray([task["target"]["disagreement_rate"] for task in tasks])
    disagreements = np.asarray([task["target"]["disagreements"] for task in tasks])
    categories = [task["task_category"] for task in tasks]
    prediction_sum = {name: np.zeros(len(tasks)) for name in model_features}
    prediction_count = {name: np.zeros(len(tasks)) for name in model_features}
    rank_score_sum = {name: np.zeros(len(tasks)) for name in model_features}
    penalties: dict[str, Counter[float]] = {
        name: Counter() for name in model_features if model_features[name]
    }
    all_indices = np.arange(len(tasks))

    for repeat in range(repeats):
        outer_folds = _folds(categories, 5, 20261207 + repeat)
        for fold_index, test in enumerate(outer_folds):
            test_array = np.array(test, dtype=int)
            train = np.setdiff1d(all_indices, test_array)
            train_categories = [categories[index] for index in train]
            for model_name, feature_names in model_features.items():
                matrix = _feature_matrix(tasks, feature_names)
                penalty = _select_penalty(
                    matrix[train],
                    y[train],
                    train_categories,
                    20271207 + repeat * 10 + fold_index,
                )
                if feature_names:
                    penalties[model_name][penalty] += 1
                prediction = _predict(matrix[train], y[train], matrix[test_array], penalty)
                prediction_sum[model_name][test_array] += prediction
                prediction_count[model_name][test_array] += 1
                rank_score_sum[model_name][test_array] += prediction - y[train].mean()

    predictions = {name: prediction_sum[name] / prediction_count[name] for name in model_features}
    rank_scores = {name: rank_score_sum[name] / prediction_count[name] for name in model_features}
    metrics = {
        name: _metrics(y, disagreements, predictions[name], rank_scores[name])
        for name in model_features
    }
    return {
        "metrics": metrics,
        "penalty_selection_counts": {
            name: {str(key): value for key, value in sorted(counts.items())}
            for name, counts in penalties.items()
        },
        "predictions": predictions,
        "rank_scores": rank_scores,
    }


def _bootstrap_intervals(
    tasks: list[dict[str, Any]],
    predictions: dict[str, np.ndarray],
    rank_scores: dict[str, np.ndarray],
    candidate_name: str,
    baseline_names: tuple[str, ...],
    samples: int = 2000,
) -> dict[str, Any]:
    y = np.asarray([task["target"]["disagreement_rate"] for task in tasks])
    disagreements = np.asarray([task["target"]["disagreements"] for task in tasks])
    rng = np.random.default_rng(20261207)
    values: dict[str, defaultdict[str, list[float]]] = {
        name: defaultdict(list) for name in predictions
    }
    deltas: defaultdict[str, list[float]] = defaultdict(list)
    for _ in range(samples):
        indices = rng.integers(0, len(tasks), size=len(tasks))
        for name, prediction in predictions.items():
            for metric, value in _metrics(
                y[indices],
                disagreements[indices],
                prediction[indices],
                rank_scores[name][indices],
            ).items():
                values[name][metric].append(value)
        candidate = predictions[candidate_name]
        for baseline_name in baseline_names:
            deltas[f"candidate_minus_{baseline_name}_brier"].append(
                _brier(y[indices], candidate[indices])
                - _brier(y[indices], predictions[baseline_name][indices])
            )

    def interval(items: list[float]) -> list[float]:
        return [float(np.quantile(items, 0.025)), float(np.quantile(items, 0.975))]

    return {
        "metric_95pct_task_bootstrap_intervals": {
            name: {metric: interval(items) for metric, items in metrics.items()}
            for name, metrics in values.items()
        },
        "brier_delta_95pct_task_bootstrap_intervals": {
            name: interval(items) for name, items in deltas.items()
        },
    }


def build_result(features_path: Path, profile: str = "standard") -> dict[str, Any]:
    source = json.loads(features_path.read_text(encoding="utf-8"))
    tasks = source["tasks"]
    if profile == "richer":
        model_features = RICHER_MODEL_FEATURES
        candidate_name = "richer_primary"
        baseline_names = ("task_mean", "counts", "starting_proxy")
    else:
        model_features = MODEL_FEATURES
        candidate_name = "semantic_plus_starting_proxy"
        baseline_names = ("task_mean", "counts", "starting_proxy")
    evaluation = cross_validate(tasks, model_features=model_features)
    bootstrap = _bootstrap_intervals(
        tasks,
        evaluation["predictions"],
        evaluation["rank_scores"],
        candidate_name,
        baseline_names,
    )
    metrics = evaluation["metrics"]
    candidate = metrics[candidate_name]
    candidate_wins = all(
        candidate["brier"] < metrics[name]["brier"] for name in baseline_names
    ) and all(candidate["log_loss"] < metrics[name]["log_loss"] for name in baseline_names)
    return {
        "schema_version": 1,
        "status": "RETROSPECTIVE_MODEL_DEVELOPMENT_COMPLETE",
        "independent_unit": "legal task",
        "tasks": len(tasks),
        "validation": {
            "outer": "20 repeats of category-balanced five-fold task-held-out validation",
            "inner": "category-balanced four-fold task-held-out selection of L2 penalty",
            "task_weighting": "equal weight per legal task",
            "bootstrap": "2,000 complete-task resamples of fixed out-of-fold predictions",
        },
        "profile": profile,
        "candidate_model": candidate_name,
        "baseline_models": list(baseline_names),
        "models": {name: features for name, features in model_features.items()},
        "metrics": metrics,
        **bootstrap,
        "penalty_selection_counts": evaluation["penalty_selection_counts"],
        "freeze_decision": (
            "CANDIDATE_SCORE_ELIGIBLE_FOR_FUTURE_FREEZE"
            if candidate_wins
            else "ABSTAIN_NO_SCORE_FREEZE"
        ),
        "task_predictions": [
            {
                "task_id": task["task_id"],
                "observed_disagreement_rate": task["target"]["disagreement_rate"],
                **{
                    f"{name}_prediction": float(evaluation["predictions"][name][index])
                    for name in model_features
                },
                **{
                    f"{name}_rank_score": float(evaluation["rank_scores"][name][index])
                    for name in model_features
                },
            }
            for index, task in enumerate(tasks)
        ],
        "claim_boundary": (
            "This is retrospective model development on 30 legal tasks. Cross-validation "
            "estimates within-source task transfer and does not replace a frozen test on a "
            "new post-training intervention."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--features", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", choices=("standard", "richer"), default="standard")
    args = parser.parse_args()
    result = build_result(args.features, profile=args.profile)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
