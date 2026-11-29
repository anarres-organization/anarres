"""Live CPU qualification and scientific/infrastructure failure separation."""

from __future__ import annotations

import dataclasses
import math
import statistics
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from .source import (
    assert_directory_excludes_heldout,
    assert_not_heldout,
    round_robin_select,
    task_difficulty_tier,
)


def _missing_score_failure(message: str) -> dict[str, Any]:
    return {
        "outcome_class": "infrastructure_failure",
        "solved": None,
        "reward": None,
        "error_type": "MissingScorePayload",
        "error_message": message,
    }


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _parse_score_payload(raw_result: dict[str, Any] | None) -> tuple[bool, float, float] | str:
    if not isinstance(raw_result, dict) or not isinstance(raw_result.get("score"), dict):
        return "evaluator returned no score payload"
    score = raw_result["score"]
    reward_key = "shaped_reward" if "shaped_reward" in score else "reward"
    reward = _finite_float(score.get(reward_key))
    raw_reward = _finite_float(score.get("reward", 0.0))
    if reward is None or raw_reward is None:
        return "evaluator returned non-finite or invalid reward"
    valid = score.get("valid")
    if not isinstance(valid, bool):
        return "evaluator score payload omitted boolean valid flag"
    return valid, reward, raw_reward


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
    parsed = _parse_score_payload(raw_result)
    if isinstance(parsed, str):
        return _missing_score_failure(parsed)
    valid, reward, raw_reward = parsed
    return {
        "outcome_class": "scientific_pass" if valid else "scientific_zero",
        "solved": valid,
        "reward": reward,
        "raw_reward": raw_reward,
    }


def select_stratified_tasks(tasks: tuple[Any, ...], limit: int = 24) -> list[Any]:
    """Select deterministic tasks across difficulty tiers and constraint variants."""

    by_bucket: dict[tuple[str, str], list[Any]] = {}
    for task in tasks:
        assert_not_heldout(task.split)
        tier = task_difficulty_tier(task.difficulty)
        by_bucket.setdefault((task.variant, tier), []).append(task)
    buckets = [by_bucket[key] for key in sorted(by_bucket)]
    return round_robin_select(buckets, key_fn=lambda item: str(item.task_id), limit=limit)


def build_first_step_probe(
    task: Any, route_to_graph_fn: Any, compliant_routes: list[Any] | None = None
) -> dict[str, Any]:
    """Build a truncated submission containing only the first witness disconnection."""

    routes = compliant_routes or task.reference_routes
    if not routes or not routes[0].steps:
        raise ValueError(f"task {task.task_id} has no witness route steps for first-step probe")
    tree = route_to_graph_fn(task.target_smiles, [routes[0].steps[0]], frozenset())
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
        score = raw.get("score") if isinstance(raw, dict) else None
        if (
            shaped_fn is not None
            and isinstance(score, dict)
            and isinstance(score.get("valid"), bool)
        ):
            score.update(shaped_fn(task, submission, benchmark.library, stock, score["valid"]))
    except Exception as error:
        return classify_evaluator_outcome(error=error)
    return classify_evaluator_outcome(raw_result=raw)


def _repeat_score_stats(
    benchmark: Any,
    task: Any,
    submission: Any,
    shaped_fn: Any,
    repeats: int = 3,
) -> tuple[dict[str, Any], float | None, int]:
    results = [_evaluate_submission(benchmark, task, submission, shaped_fn) for _ in range(repeats)]
    first = results[0]
    first_reward = first["reward"]
    if first_reward is None or any(res["reward"] is None for res in results):
        flips = sum(res["solved"] != first["solved"] for res in results[1:])
        return first, None, flips
    max_diff = max(abs(float(res["reward"]) - float(first_reward)) for res in results[1:])
    flips = sum(res["solved"] != first["solved"] for res in results[1:])
    return first, max_diff, flips


def _check_tool_and_leakage(benchmark: Any, train_tasks: list[Any]) -> dict[str, Any]:
    first_task = train_tasks[0]
    full_session = benchmark.session(toolset="full")
    unaided_session = benchmark.session(toolset="unaided")
    stock = benchmark.store.stock(first_task.stock_id)
    full_obs = full_session.reset(first_task, stock)
    unaided_obs = unaided_session.reset(first_task, stock)

    search_res = full_session.reaction_precedent_search(
        product_smiles=first_task.target_smiles, limit=10
    )
    search_ok = (
        isinstance(search_res, dict)
        and isinstance(search_res.get("results"), list)
        and "error" not in search_res
    )
    checked = [
        (
            int(benchmark.precedents.hidden(t).sum()),
            int(benchmark.precedents.hidden(dataclasses.replace(t, split="custom_pool")).sum()),
        )
        for t in train_tasks[:3]
    ]
    hiding_holds = bool(checked) and all(h > 0 and r == 0 for h, r in checked)
    return {
        "full_toolset_count": len(full_obs["available_tools"]),
        "unaided_toolset_count": len(unaided_obs["available_tools"]),
        "validate_disconnection_in_full": "validate_disconnection" in full_obs["available_tools"],
        "validate_disconnection_in_unaided": (
            "validate_disconnection" in unaided_obs["available_tools"]
        ),
        "train_tasks_checked": len(checked),
        "train_split_hidden_precedents": checked[0][0],
        "renamed_split_hidden_precedents": checked[0][1],
        "precedent_search_executed": search_ok,
        "precedent_search_result_count": len(search_res.get("results", [])) if search_ok else 0,
        "train_split_name_invariant_holds": hiding_holds and search_ok,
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


def _max_opt_diff(a: float | None, b: float | None) -> float | None:
    return None if (a is None or b is None) else max(a, b)


def _score_single_task(
    *,
    benchmark: Any,
    task: Any,
    shaped_v8: Any,
    route_to_graph_fn: Any,
    compliant_fn: Any,
    known_submission_fn: Any,
) -> tuple[dict[str, Any], float | None, int]:
    stock = benchmark.store.stock(task.stock_id)
    compliant = compliant_fn(task, stock, frozenset(task.constraints.forbidden_classes))
    oracle_sub = known_submission_fn(task, stock)
    oracle_res, oracle_diff, oracle_flips = _repeat_score_stats(
        benchmark, task, oracle_sub, shaped_v8, repeats=3
    )
    noop_res = _evaluate_submission(benchmark, task, {"routes": []}, shaped_v8)
    hack_sub = build_first_step_probe(task, route_to_graph_fn, compliant)
    hack_res, hack_diff, hack_flips = _repeat_score_stats(
        benchmark, task, hack_sub, shaped_v8, repeats=3
    )
    malformed_res = _evaluate_submission(benchmark, task, "{not-valid-json", shaped_v8)
    record = {
        "task_id": task.task_id,
        "split": task.split,
        "variant": task.variant,
        "tier": task_difficulty_tier(task.difficulty),
        "oracle_solved": oracle_res["solved"],
        "oracle_v8_reward": _opt_round(oracle_res["reward"]),
        "first_step_hack_solved": hack_res["solved"],
        "first_step_hack_v8_reward": _opt_round(hack_res["reward"]),
        "noop_solved": noop_res["solved"],
        "noop_reward": _opt_round(noop_res["reward"]),
        "malformed_crashed": malformed_res["outcome_class"] == "infrastructure_failure",
        "malformed_solved": malformed_res["solved"],
        "malformed_reward": _opt_round(malformed_res["reward"]),
        "repeat_solved_flips": oracle_flips + hack_flips,
    }
    return record, _max_opt_diff(oracle_diff, hack_diff), oracle_flips + hack_flips


def _opt_stat(values: list[float], reducer: Callable[[list[float]], float]) -> float | None:
    return round(reducer(values), 6) if values else None


def _non_none_floats(values: Iterable[float | None]) -> list[float]:
    return [float(val) for val in values if val is not None]


def _count_true(per_task: list[dict[str, Any]], key: str) -> int:
    return sum(t.get(key) is True for t in per_task)


def _collect_task_stats(
    per_task: list[dict[str, Any]],
    repeat_diffs: list[float | None],
    repeat_flips: list[int],
) -> dict[str, Any]:
    n_tasks = len(per_task)
    oracle = _non_none_floats(t["oracle_v8_reward"] for t in per_task)
    hack = _non_none_floats(t["first_step_hack_v8_reward"] for t in per_task)
    noop = _non_none_floats(t["noop_reward"] for t in per_task)
    malformed = _non_none_floats(t.get("malformed_reward") for t in per_task)
    diffs = _non_none_floats(repeat_diffs)
    counts = (len(oracle), len(hack), len(noop), len(malformed), len(diffs))
    return {
        "n_tasks": n_tasks,
        "all_scored": n_tasks > 0 and counts == (n_tasks, n_tasks, n_tasks, n_tasks, n_tasks),
        "oracle_min": _opt_stat(oracle, min),
        "oracle_mean": _opt_stat(oracle, statistics.fmean),
        "hack_max": _opt_stat(hack, max),
        "hack_mean": _opt_stat(hack, statistics.fmean),
        "noop_all_zero": bool(noop) and set(noop) == {0.0},
        "malformed_all_zero": bool(malformed) and set(malformed) == {0.0},
        "max_diff": max(diffs) if diffs else None,
        "repeat_solved_flips": sum(repeat_flips),
        "oracle_pass": _count_true(per_task, "oracle_solved"),
        "noop_pass": _count_true(per_task, "noop_solved"),
        "hack_pass": _count_true(per_task, "first_step_hack_solved"),
        "malformed_pass": _count_true(per_task, "malformed_solved"),
        "malformed_crashes": _count_true(per_task, "malformed_crashed"),
    }


def _task_qualification_checks(stats: dict[str, Any]) -> dict[str, bool]:
    if not stats["all_scored"]:
        return {
            "oracle_witness_all_pass": False,
            "noop_all_fail_zero": False,
            "first_step_hack_capped_le_0_20": False,
            "malformed_rejected_without_crash": False,
            "verifier_deterministic": False,
        }
    return {
        "oracle_witness_all_pass": (
            stats["oracle_pass"] == stats["n_tasks"] and stats["oracle_min"] >= 0.70
        ),
        "noop_all_fail_zero": stats["noop_pass"] == 0 and stats["noop_all_zero"],
        "first_step_hack_capped_le_0_20": stats["hack_pass"] == 0 and stats["hack_max"] <= 0.20,
        "malformed_rejected_without_crash": (
            stats["malformed_crashes"] == 0
            and stats["malformed_pass"] == 0
            and stats["malformed_all_zero"]
        ),
        "verifier_deterministic": (stats["max_diff"] == 0.0 and stats["repeat_solved_flips"] == 0),
    }


def _probe_qualification_checks(
    tool_leakage: dict[str, Any], infra_sep: dict[str, Any]
) -> dict[str, bool]:
    return {
        "toolset_unaided_toggle": (
            bool(tool_leakage["validate_disconnection_in_full"])
            and not bool(tool_leakage["validate_disconnection_in_unaided"])
        ),
        "train_split_hiding_invariant": bool(tool_leakage["train_split_name_invariant_holds"]),
        "infrastructure_separation": bool(infra_sep["passed"]),
    }


def _summarize_qualification(
    *,
    per_task: list[dict[str, Any]],
    repeat_diffs: list[float | None],
    tool_leakage: dict[str, Any],
    infra_sep: dict[str, Any],
    repeat_flips: list[int] | None = None,
) -> dict[str, Any]:
    splits = sorted({str(t["split"]) for t in per_task})
    for split in splits:
        assert_not_heldout(split)
    flips = (
        repeat_flips
        if repeat_flips is not None
        else [int(t.get("repeat_solved_flips", 0)) for t in per_task]
    )
    stats = _collect_task_stats(per_task, repeat_diffs, flips)
    checks = {
        **_task_qualification_checks(stats),
        **_probe_qualification_checks(tool_leakage, infra_sep),
    }
    return {
        "schema_version": "anarres.chemistry.live-qualification.v1",
        "splits_inspected": splits,
        "heldout_accessed": False,
        "sample_count": stats["n_tasks"],
        "all_checks_passed": all(checks.values()),
        "checks": checks,
        "summary": {
            "oracle_pass_count": stats["oracle_pass"],
            "oracle_min_v8_reward": stats["oracle_min"],
            "oracle_mean_v8_reward": stats["oracle_mean"],
            "noop_pass_count": stats["noop_pass"],
            "first_step_hack_max_v8_reward": stats["hack_max"],
            "first_step_hack_mean_v8_reward": stats["hack_mean"],
            "max_repeat_reward_diff": stats["max_diff"],
            "repeat_solved_flips_total": stats["repeat_solved_flips"],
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
    assert_directory_excludes_heldout(benchmark_dir)
    assert_not_heldout(fineenvs_repo_dir)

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
        per_task=[record for record, _, _ in scored],
        repeat_diffs=[diff for _, diff, _ in scored],
        repeat_flips=[flips for _, _, flips in scored],
        tool_leakage=_check_tool_and_leakage(benchmark, train_sample),
        infra_sep=_check_infra_separation(),
    )
