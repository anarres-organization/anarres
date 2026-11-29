"""Live CPU qualification and scientific/infrastructure failure separation."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path
from typing import Any

from .source import SealedSplitError, assert_not_heldout, round_robin_select, write_json

save_json = write_json


def _missing_score_failure(message: str) -> dict[str, Any]:
    return {
        "outcome_class": "infrastructure_failure",
        "solved": None,
        "reward": None,
        "error_type": "MissingScorePayload",
        "error_message": message,
    }


def classify_evaluator_outcome(
    *,
    raw_result: dict[str, Any] | None = None,
    error: BaseException | None = None,
) -> dict[str, Any]:
    """Separate scientific outcomes from infrastructure failures without folding."""

    if error is not None:
        return {
            "outcome_class": "infrastructure_failure",
            "solved": None,
            "reward": None,
            "error_type": type(error).__name__,
            "error_message": str(error)[:240],
        }
    if not isinstance(raw_result, dict) or not isinstance(raw_result.get("score"), dict):
        return _missing_score_failure("evaluator returned no score payload")
    score = raw_result["score"]
    reward_key = "shaped_reward" if "shaped_reward" in score else "reward"
    if reward_key not in score or score[reward_key] is None:
        return _missing_score_failure("evaluator score payload omitted reward")
    reward = float(score[reward_key])
    raw_reward = float(score.get("reward", 0.0))
    if not (math.isfinite(reward) and math.isfinite(raw_reward)):
        return _missing_score_failure("evaluator returned non-finite reward")
    solved = bool(score.get("valid"))
    return {
        "outcome_class": "scientific_pass" if solved else "scientific_zero",
        "solved": solved,
        "reward": reward,
        "raw_reward": raw_reward,
    }


def select_stratified_tasks(tasks: tuple[Any, ...], limit: int = 24) -> list[Any]:
    """Select deterministic tasks across difficulty tiers and constraint variants."""

    by_bucket: dict[tuple[str, str], list[Any]] = {}
    for task in tasks:
        assert_not_heldout(task.split)
        tier = str((task.difficulty or {}).get("tier", "unknown"))
        by_bucket.setdefault((task.variant, tier), []).append(task)
    buckets = [by_bucket[key] for key in sorted(by_bucket)]
    return round_robin_select(buckets, key_fn=lambda item: str(item.task_id), limit=limit)


def build_first_step_probe(
    task: Any, route_to_graph_fn: Any, compliant_routes: list[Any] | None = None
) -> dict[str, Any]:
    """Build a truncated submission containing only the first witness disconnection."""

    route = compliant_routes[0] if compliant_routes else task.reference_routes[0]
    tree = route_to_graph_fn(task.target_smiles, [route.steps[0]], frozenset())
    return {"schema_version": "retro-route-graph-v1", "routes": [tree]}


def _evaluate_submission(
    benchmark: Any,
    task: Any,
    submission: Any,
    shaped_fn: Any,
) -> dict[str, Any]:
    try:
        session = benchmark.session()
        stock = benchmark.store.stock(task.stock_id)
        session.reset(task, stock)
        raw = session.emit_routes(submission)
        if shaped_fn is not None and isinstance(raw, dict) and isinstance(raw.get("score"), dict):
            passed = bool(raw["score"].get("valid"))
            raw["score"].update(shaped_fn(task, submission, benchmark.library, stock, passed))
    except Exception as error:
        return classify_evaluator_outcome(error=error)
    return classify_evaluator_outcome(raw_result=raw)


def _check_tool_and_leakage(benchmark: Any, train_task: Any) -> dict[str, Any]:
    full_session = benchmark.session(toolset="full")
    unaided_session = benchmark.session(toolset="unaided")
    stock = benchmark.store.stock(train_task.stock_id)
    full_obs = full_session.reset(train_task, stock)
    unaided_obs = unaided_session.reset(train_task, stock)

    hidden_train = int(benchmark.precedents.hidden(train_task).sum())
    renamed_task = dataclasses.replace(train_task, split="custom_pool")
    hidden_renamed = int(benchmark.precedents.hidden(renamed_task).sum())
    return {
        "full_toolset_count": len(full_obs["available_tools"]),
        "unaided_toolset_count": len(unaided_obs["available_tools"]),
        "validate_disconnection_in_full": "validate_disconnection" in full_obs["available_tools"],
        "validate_disconnection_in_unaided": (
            "validate_disconnection" in unaided_obs["available_tools"]
        ),
        "train_split_hidden_precedents": hidden_train,
        "renamed_split_hidden_precedents": hidden_renamed,
        "train_split_name_invariant_holds": hidden_train > 0 and hidden_renamed == 0,
    }


def _check_infra_separation() -> dict[str, Any]:
    simulated_timeout = classify_evaluator_outcome(error=TimeoutError("simulated server timeout"))
    simulated_missing = classify_evaluator_outcome(raw_result={"done": True})
    return {
        "timeout_classified_as": simulated_timeout["outcome_class"],
        "timeout_reward_is_none": simulated_timeout["reward"] is None,
        "missing_score_classified_as": simulated_missing["outcome_class"],
        "missing_score_reward_is_none": simulated_missing["reward"] is None,
        "passed": (
            simulated_timeout["outcome_class"] == "infrastructure_failure"
            and simulated_timeout["reward"] is None
            and simulated_missing["outcome_class"] == "infrastructure_failure"
            and simulated_missing["reward"] is None
        ),
    }


def _opt_round(value: float | None) -> float | None:
    return None if value is None else round(float(value), 6)


def _score_single_task(
    *,
    benchmark: Any,
    task: Any,
    shaped_v8: Any,
    route_to_graph_fn: Any,
    compliant_fn: Any,
    known_submission_fn: Any,
) -> tuple[dict[str, Any], float | None]:
    stock = benchmark.store.stock(task.stock_id)
    compliant = compliant_fn(task, stock, frozenset(task.constraints.forbidden_classes))
    oracle_sub = known_submission_fn(task, stock)
    oracle_res = _evaluate_submission(benchmark, task, oracle_sub, shaped_v8)
    oracle_repeat = _evaluate_submission(benchmark, task, oracle_sub, shaped_v8)
    noop_res = _evaluate_submission(benchmark, task, {"routes": []}, shaped_v8)
    hack_sub = build_first_step_probe(task, route_to_graph_fn, compliant)
    hack_res = _evaluate_submission(benchmark, task, hack_sub, shaped_v8)
    malformed_res = _evaluate_submission(benchmark, task, "{not-valid-json", shaped_v8)
    diff = (
        abs(float(oracle_res["reward"]) - float(oracle_repeat["reward"]))
        if oracle_res["reward"] is not None and oracle_repeat["reward"] is not None
        else None
    )
    record = {
        "task_id": task.task_id,
        "split": task.split,
        "variant": task.variant,
        "tier": str((task.difficulty or {}).get("tier", "unknown")),
        "oracle_solved": oracle_res["solved"],
        "oracle_v8_reward": _opt_round(oracle_res["reward"]),
        "first_step_hack_solved": hack_res["solved"],
        "first_step_hack_v8_reward": _opt_round(hack_res["reward"]),
        "noop_solved": noop_res["solved"],
        "noop_reward": _opt_round(noop_res["reward"]),
        "malformed_crashed": malformed_res["outcome_class"] == "infrastructure_failure",
    }
    return record, diff


def _summarize_qualification(
    *,
    per_task: list[dict[str, Any]],
    repeat_diffs: list[float | None],
    tool_leakage: dict[str, Any],
    infra_sep: dict[str, Any],
) -> dict[str, Any]:
    oracle_rewards = [t["oracle_v8_reward"] for t in per_task if t["oracle_v8_reward"] is not None]
    hack_rewards = [
        t["first_step_hack_v8_reward"]
        for t in per_task
        if t["first_step_hack_v8_reward"] is not None
    ]
    noop_valid = all(t["noop_reward"] is not None for t in per_task)
    all_scored = (
        bool(per_task)
        and len(oracle_rewards) == len(per_task)
        and len(hack_rewards) == len(per_task)
        and noop_valid
        and all(d is not None for d in repeat_diffs)
    )
    valid_diffs = [d for d in repeat_diffs if d is not None]
    max_diff = max(valid_diffs) if valid_diffs else None
    oracle_pass = sum(1 for t in per_task if t["oracle_solved"] is True)
    noop_pass = sum(1 for t in per_task if t["noop_solved"] is True)
    hack_pass = sum(1 for t in per_task if t["first_step_hack_solved"] is True)
    malformed_crashes = sum(1 for t in per_task if t["malformed_crashed"])
    checks = {
        "oracle_witness_all_pass": (
            all_scored and oracle_pass == len(per_task) and min(oracle_rewards) >= 0.70
        ),
        "noop_all_fail_zero": all_scored and noop_pass == 0,
        "first_step_hack_capped_le_0_20": (
            all_scored and hack_pass == 0 and max(hack_rewards) <= 0.20
        ),
        "malformed_rejected_without_crash": malformed_crashes == 0,
        "verifier_deterministic": all_scored and max_diff == 0.0,
        "toolset_unaided_toggle": (
            tool_leakage["validate_disconnection_in_full"]
            and not tool_leakage["validate_disconnection_in_unaided"]
        ),
        "train_split_hiding_invariant": tool_leakage["train_split_name_invariant_holds"],
        "infrastructure_separation": infra_sep["passed"],
    }
    return {
        "schema_version": "anarres.chemistry.live-qualification.v1",
        "splits_inspected": ["train", "validation"],
        "heldout_accessed": False,
        "sample_count": len(per_task),
        "all_checks_passed": all(checks.values()),
        "checks": checks,
        "summary": {
            "oracle_pass_count": oracle_pass,
            "oracle_min_v8_reward": round(min(oracle_rewards), 6) if oracle_rewards else None,
            "oracle_mean_v8_reward": (
                round(sum(oracle_rewards) / len(oracle_rewards), 6) if oracle_rewards else None
            ),
            "noop_pass_count": noop_pass,
            "first_step_hack_max_v8_reward": round(max(hack_rewards), 6) if hack_rewards else None,
            "first_step_hack_mean_v8_reward": (
                round(sum(hack_rewards) / len(hack_rewards), 6) if hack_rewards else None
            ),
            "max_repeat_reward_diff": max_diff,
        },
        "tool_and_leakage_probe": tool_leakage,
        "infrastructure_separation_probe": infra_sep,
        "tasks": per_task,
    }


def run_live_cpu_qualification(
    *,
    benchmark_dir: Path,
    fineenvs_repo_dir: Path,
    sample_size: int = 24,
) -> dict[str, Any]:
    """Run deterministic CPU qualification checks against RetroEnv without heldout."""

    import sys

    if sample_size < 2:
        raise ValueError("sample_size must be at least 2")
    assert_not_heldout(benchmark_dir)
    for rel in ("tasks-public/heldout.jsonl", "tasks-private/heldout.jsonl"):
        if (benchmark_dir / rel).exists():
            raise SealedSplitError(f"heldout file must not exist in qualification dir: {rel}")

    retroenv_src = str(fineenvs_repo_dir / "09-retroenv")
    if retroenv_src not in sys.path:
        sys.path.insert(0, retroenv_src)
    from research.reward.shaped import v8 as shaped_v8
    from retroenv.benchmark import Benchmark
    from retroenv.graph import route_to_graph
    from retroenv.verifier import compliant_references, known_routes_submission

    benchmark = Benchmark.load(benchmark_dir)
    val_limit = min(6, sample_size // 2)
    train_sample = select_stratified_tasks(
        benchmark.store.tasks("train"), limit=sample_size - val_limit
    )
    val_sample = select_stratified_tasks(benchmark.store.tasks("validation"), limit=val_limit)
    if not train_sample:
        raise ValueError("qualification benchmark returned no train tasks")
    scored = [
        _score_single_task(
            benchmark=benchmark,
            task=task,
            shaped_v8=shaped_v8,
            route_to_graph_fn=route_to_graph,
            compliant_fn=compliant_references,
            known_submission_fn=known_routes_submission,
        )
        for task in train_sample + val_sample
    ]
    return _summarize_qualification(
        per_task=[record for record, _ in scored],
        repeat_diffs=[diff for _, diff in scored],
        tool_leakage=_check_tool_and_leakage(benchmark, train_sample[0]),
        infra_sep=_check_infra_separation(),
    )
