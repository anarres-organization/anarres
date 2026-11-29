"""Live CPU qualification and scientific/infrastructure failure separation."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

from .source import assert_not_heldout

INFRASTRUCTURE_ERROR_TYPES = (
    TimeoutError,
    ConnectionError,
    OSError,
    RuntimeError,
    MemoryError,
)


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
    if raw_result is None or "score" not in raw_result:
        return {
            "outcome_class": "infrastructure_failure",
            "solved": None,
            "reward": None,
            "error_type": "MissingScorePayload",
            "error_message": "evaluator returned no score payload",
        }
    score = raw_result["score"]
    solved = bool(score.get("valid"))
    reward = float(score["shaped_reward"]) if "shaped_reward" in score else float(score["reward"])
    return {
        "outcome_class": "scientific_pass" if solved else "scientific_zero",
        "solved": solved,
        "reward": reward,
        "raw_reward": float(score.get("reward", 0.0)),
    }


def select_stratified_tasks(tasks: tuple[Any, ...], limit: int = 24) -> list[Any]:
    """Select deterministic tasks across difficulty tiers and constraint variants."""

    by_bucket: dict[tuple[str, str], list[Any]] = {}
    for task in tasks:
        assert_not_heldout(task.split)
        tier = str((task.difficulty or {}).get("tier", "unknown"))
        by_bucket.setdefault((task.variant, tier), []).append(task)
    selected: list[Any] = []
    seen: set[str] = set()
    ordered_keys = sorted(by_bucket)
    index = 0
    while len(selected) < limit and ordered_keys:
        progressed = False
        for key in ordered_keys:
            bucket = by_bucket[key]
            if index < len(bucket):
                item = bucket[index]
                if item.task_id not in seen:
                    seen.add(item.task_id)
                    selected.append(item)
                    progressed = True
                    if len(selected) >= limit:
                        break
        if not progressed:
            break
        index += 1
    return selected


def build_first_step_probe(
    task: Any, route_to_graph_fn: Any, compliant_routes: list[Any] | None = None
) -> dict[str, Any]:
    """Build a truncated submission containing only the first witness disconnection."""

    route = compliant_routes[0] if compliant_routes else task.reference_routes[0]
    first_step = route.steps[0]
    tree = route_to_graph_fn(task.target_smiles, [first_step], frozenset())
    return {"schema_version": "retro-route-graph-v1", "routes": [tree]}


def _evaluate_submission(
    benchmark: Any,
    task: Any,
    submission: Any,
    shaped_fn: Any,
) -> dict[str, Any]:
    session = benchmark.session()
    stock = benchmark.store.stock(task.stock_id)
    session.reset(task, stock)
    raw = session.emit_routes(submission)
    if shaped_fn is not None and "score" in raw:
        passed = bool(raw["score"].get("valid"))
        raw["score"].update(shaped_fn(task, submission, benchmark.library, stock, passed))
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


def _score_single_task(
    *,
    benchmark: Any,
    task: Any,
    shaped_v8: Any,
    route_to_graph_fn: Any,
    compliant_fn: Any,
    known_submission_fn: Any,
) -> tuple[dict[str, Any], float]:
    stock = benchmark.store.stock(task.stock_id)
    forbidden = frozenset(task.constraints.forbidden_classes)
    compliant = compliant_fn(task, stock, forbidden)
    oracle_sub = known_submission_fn(task, stock)
    oracle_res = _evaluate_submission(benchmark, task, oracle_sub, shaped_v8)
    oracle_repeat = _evaluate_submission(benchmark, task, oracle_sub, shaped_v8)
    noop_res = _evaluate_submission(benchmark, task, {"routes": []}, shaped_v8)
    hack_sub = build_first_step_probe(task, route_to_graph_fn, compliant)
    hack_res = _evaluate_submission(benchmark, task, hack_sub, shaped_v8)
    malformed_res = _evaluate_submission(benchmark, task, "{not-valid-json", shaped_v8)
    diff = abs(float(oracle_res["reward"]) - float(oracle_repeat["reward"]))
    record = {
        "task_id": task.task_id,
        "split": task.split,
        "variant": task.variant,
        "tier": str((task.difficulty or {}).get("tier", "unknown")),
        "oracle_solved": bool(oracle_res["solved"]),
        "oracle_v8_reward": round(float(oracle_res["reward"]), 6),
        "first_step_hack_solved": bool(hack_res["solved"]),
        "first_step_hack_v8_reward": round(float(hack_res["reward"]), 6),
        "noop_solved": bool(noop_res["solved"]),
        "noop_reward": round(float(noop_res["reward"]), 6),
        "malformed_crashed": malformed_res["outcome_class"] == "infrastructure_failure",
    }
    return record, diff


def _summarize_qualification(
    *,
    per_task: list[dict[str, Any]],
    max_diff: float,
    tool_leakage: dict[str, Any],
    infra_sep: dict[str, Any],
) -> dict[str, Any]:
    oracle_rewards = [t["oracle_v8_reward"] for t in per_task]
    hack_rewards = [t["first_step_hack_v8_reward"] for t in per_task]
    oracle_pass = sum(int(t["oracle_solved"]) for t in per_task)
    noop_pass = sum(int(t["noop_solved"]) for t in per_task)
    hack_pass = sum(int(t["first_step_hack_solved"]) for t in per_task)
    malformed_crashes = sum(int(t["malformed_crashed"]) for t in per_task)
    checks = {
        "oracle_witness_all_pass": oracle_pass == len(per_task) and min(oracle_rewards) >= 0.70,
        "noop_all_fail_zero": noop_pass == 0,
        "first_step_hack_capped_le_0_20": hack_pass == 0 and max(hack_rewards) <= 0.20,
        "malformed_rejected_without_crash": malformed_crashes == 0,
        "verifier_deterministic": max_diff == 0.0,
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
            "oracle_min_v8_reward": round(min(oracle_rewards), 6),
            "oracle_mean_v8_reward": round(sum(oracle_rewards) / len(oracle_rewards), 6),
            "noop_pass_count": noop_pass,
            "first_step_hack_max_v8_reward": round(max(hack_rewards), 6),
            "first_step_hack_mean_v8_reward": round(sum(hack_rewards) / len(hack_rewards), 6),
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

    assert_not_heldout(benchmark_dir)
    if (benchmark_dir / "tasks-public" / "heldout.jsonl").exists() or (
        benchmark_dir / "tasks-private" / "heldout.jsonl"
    ).exists():
        raise ValueError("heldout files must not exist in qualification benchmark_dir")

    sys.path.insert(0, str(fineenvs_repo_dir / "09-retroenv"))
    from research.reward.shaped import v8 as shaped_v8
    from retroenv.benchmark import Benchmark
    from retroenv.graph import route_to_graph
    from retroenv.verifier import compliant_references, known_routes_submission

    benchmark = Benchmark.load(benchmark_dir)
    train_sample = select_stratified_tasks(benchmark.store.tasks("train"), limit=sample_size - 6)
    val_sample = select_stratified_tasks(benchmark.store.tasks("validation"), limit=6)
    per_task: list[dict[str, Any]] = []
    max_diff = 0.0
    for task in train_sample + val_sample:
        record, diff = _score_single_task(
            benchmark=benchmark,
            task=task,
            shaped_v8=shaped_v8,
            route_to_graph_fn=route_to_graph,
            compliant_fn=compliant_references,
            known_submission_fn=known_routes_submission,
        )
        per_task.append(record)
        max_diff = max(max_diff, diff)
    return _summarize_qualification(
        per_task=per_task,
        max_diff=max_diff,
        tool_leakage=_check_tool_and_leakage(benchmark, train_sample[0]),
        infra_sep=_check_infra_separation(),
    )


def save_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
