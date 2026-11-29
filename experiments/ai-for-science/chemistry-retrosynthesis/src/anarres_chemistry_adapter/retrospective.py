"""Retrospective evidence bridge over released RetroEnv GRPO and frontier runs."""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

from .source import (
    assert_directory_excludes_heldout,
    assert_not_heldout,
    count_tiers_and_variants,
    read_json,
    read_jsonl,
)

RUN_ORDER = (
    "easy2k-shaped-think-r2",
    "think-mixed-r3",
    "think-mixed-r4",
    "easy2k-shaped-r1",
    "easy2k-shaped-r1-cont",
    "easy2k-shaped-r1-cont3",
)
POOL_NAMES = (
    "train-easy2k",
    "train-mixed2k",
    "train-mixed-fresh",
    "train-easy2k-after-r1",
    "train-easy2k-after-cont",
)


def wilson_interval(
    successes: float, total: int, z: float = 1.959963984540054
) -> tuple[float, float]:
    """Compute a 95% Wilson score interval for a binomial proportion."""

    if isinstance(total, bool) or total <= 0:
        raise ValueError("total must be positive")
    if isinstance(successes, bool) or not (
        math.isfinite(successes) and -1e-9 <= successes <= total + 1e-9
    ):
        raise ValueError("successes must lie within [0, total]")
    if isinstance(z, bool) or not math.isfinite(z) or z < 0:
        raise ValueError("z must be finite and non-negative")
    p = max(0.0, min(1.0, successes / total))
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _sign_flip_p_value(
    diffs: list[int], observed: float, n_resamples: int, rng: random.Random
) -> float:
    if not any(diffs):
        return 1.0
    n = len(diffs)
    ge_count = sum(
        1
        for _ in range(n_resamples)
        if abs(sum(d if rng.random() < 0.5 else -d for d in diffs) / n) >= abs(observed) - 1e-12
    )
    return (ge_count + 1) / (n_resamples + 1)


def bootstrap_paired_diff_ci(
    baseline: list[int],
    candidate: list[int],
    *,
    n_resamples: int = 5000,
    seed: int = 42,
) -> dict[str, Any]:
    """Paired task-level bootstrap CI and two-sided sign-flip permutation p-value."""

    if len(baseline) != len(candidate) or not baseline:
        raise ValueError("baseline and candidate must be non-empty equal-length lists")
    if n_resamples <= 0:
        raise ValueError("n_resamples must be positive")
    n = len(baseline)
    diffs = [c - b for b, c in zip(baseline, candidate, strict=True)]
    observed = sum(diffs) / n
    rng = random.Random(seed)
    boot_means = sorted(
        sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_resamples)
    )
    lo = boot_means[int(0.025 * n_resamples)]
    hi = boot_means[min(n_resamples - 1, int(0.975 * n_resamples))]
    p_val = _sign_flip_p_value(diffs, observed, n_resamples, rng)
    return {
        "n_tasks": n,
        "resampling_unit": "core150_task",
        "baseline_rate": round(sum(baseline) / n, 4),
        "candidate_rate": round(sum(candidate) / n, 4),
        "diff": round(observed, 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "p_val": round(p_val, 6),
        "test": "paired_task_sign_flip_permutation",
    }


def _summarize_single_run(
    run_name: str,
    run_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    thinking = bool(run_rows[0]["thinking"])
    base = baseline["thinking"] if thinking else baseline["non-thinking"]
    peak = max(run_rows, key=lambda item: float(item["pass_at_1"]))
    last = run_rows[-1]
    start_parent_step = int(run_rows[0]["step"]) - int(run_rows[0]["local_step"])
    lo, hi = wilson_interval(float(peak["pass_at_1"]) * int(peak["tasks"]), int(peak["tasks"]))
    return {
        "run": run_name,
        "pool": run_rows[0]["pool"],
        "thinking": thinking,
        "complete_checkpoints": len(run_rows),
        "start_parent_step": start_parent_step,
        "is_continuation": start_parent_step > 0,
        "baseline_pass_at_1": float(base["pass_at_1"]),
        "baseline_pass_at_4": float(base["pass_at_4"]),
        "peak_step": int(peak["step"]),
        "peak_local_step": int(peak["local_step"]),
        "peak_pass_at_1": float(peak["pass_at_1"]),
        "peak_pass_at_1_ci95_wilson": [lo, hi],
        "ci95_method": "conservative_task_wilson_at_n_tasks_on_4_attempt_mean",
        "peak_episodes_graded": int(peak.get("episodes_graded", int(peak["tasks"]) * 4)),
        "peak_episodes_expected": int(peak.get("episodes_expected", int(peak["tasks"]) * 4)),
        "peak_pass_at_4": float(peak["pass_at_4"]),
        "peak_utility_pass_at_1": round(float(peak["pass_at_1"]) - float(base["pass_at_1"]), 4),
        "peak_tiers_first_attempt": peak["tiers_first_attempt"],
        "final_step": int(last["step"]),
        "final_pass_at_1": float(last["pass_at_1"]),
        "final_episodes_graded": int(last.get("episodes_graded", int(last["tasks"]) * 4)),
        "final_episodes_expected": int(last.get("episodes_expected", int(last["tasks"]) * 4)),
        "post_peak_collapse_pass_at_1": round(
            float(last["pass_at_1"]) - float(peak["pass_at_1"]), 4
        ),
    }


def _partition_checkpoints(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], list[str], int]:
    by_run: dict[str, list[dict[str, Any]]] = {}
    incomplete_ids: list[str] = []
    complete_count = 0
    for row in rows:
        if row.get("complete") is True:
            complete_count += 1
            by_run.setdefault(str(row["run"]), []).append(row)
        else:
            incomplete_ids.append(f"{row['run']}/{row['checkpoint']}")
    return by_run, incomplete_ids, complete_count


def summarize_checkpoint_runs(checkpoints_payload: dict[str, Any]) -> dict[str, Any]:
    """Summarize complete vs incomplete checkpoints and per-run peak vs final collapse."""

    baseline = checkpoints_payload["baseline"]
    rows = checkpoints_payload["checkpoints"]
    by_run, incomplete_ids, complete_count = _partition_checkpoints(rows)
    ordered_runs = [*(r for r in RUN_ORDER if r in by_run), *sorted(set(by_run) - set(RUN_ORDER))]
    run_summaries = [
        _summarize_single_run(
            run_name,
            sorted(by_run[run_name], key=lambda item: int(item["local_step"])),
            baseline,
        )
        for run_name in ordered_runs
    ]
    return {
        "total_checkpoints": len(rows),
        "complete_checkpoints": complete_count,
        "incomplete_checkpoints": len(incomplete_ids),
        "incomplete_checkpoint_ids": incomplete_ids,
        "continuation_confound_note": (
            "think-mixed-r3 resumed from easy2k-shaped-think-r2 step 125 and think-mixed-r4 "
            "resumed from think-mixed-r3 step 425 (similarly r1-cont and r1-cont3 continued r1); "
            "pool composition and cumulative RL training steps are confounded retrospectively, "
            "motivating matched-budget from-base prospective comparisons."
        ),
        "runs": run_summaries,
    }


def _opus_split_summary(
    board_rows: list[dict[str, Any]],
    opus_split: dict[str, Any],
    *,
    total_source_key: str,
    total_output_key: str,
    answered_output_key: str,
    unit_of_analysis: str,
    every_attempt_declined_tasks: int | None = None,
    max_answered_tasks: int | None = None,
    clustered_note: str | None = None,
) -> dict[str, Any]:
    opus_row = next((m for m in board_rows if m.get("model") == "claude-opus-5-5"), None)
    if opus_row is None:
        raise ValueError("claude-opus-5-5 entry missing from frontier board")
    answered = int(opus_split["answered"])
    solved = int(opus_split["solved_answered"])
    if answered <= 0:
        raise ValueError("answered count must be positive to compute answered-only pass rate")
    ci95 = None if clustered_note is not None else list(wilson_interval(solved, answered))
    payload: dict[str, Any] = {
        total_output_key: int(opus_row[total_source_key]),
        "declined": int(opus_row["declined"]),
        "refusal_rate": float(opus_row["refused"]),
        "raw_pass1": float(opus_row["pass1"]),
        answered_output_key: answered,
        "solved_among_answered": solved,
        "scientific_pass1_answered_only": round(solved / answered, 4),
        "scientific_pass1_answered_ci95_wilson": ci95,
        "unit_of_analysis": unit_of_analysis,
    }
    if every_attempt_declined_tasks is not None:
        payload["every_attempt_declined_tasks"] = every_attempt_declined_tasks
    if max_answered_tasks is not None:
        payload["max_answered_tasks"] = max_answered_tasks
    if clustered_note is not None:
        payload["ci95_omission_reason"] = clustered_note
    return payload


def analyze_frontier_refusals(frontier_payload: dict[str, Any]) -> dict[str, Any]:
    """Quantify raw vs refusal-separated scientific pass rates in frontier.json."""

    opus_meta = frontier_payload["opus"]
    core30_opus = opus_meta["core30"]
    every_attempt_declined = int(core30_opus["every_attempt"])
    return {
        "core30_claude_opus": _opus_split_summary(
            frontier_payload["core30"],
            core30_opus,
            total_source_key="attempts",
            total_output_key="attempts",
            answered_output_key="answered_attempts",
            unit_of_analysis="answered_attempts_clustered_within_at_most_12_tasks",
            every_attempt_declined_tasks=every_attempt_declined,
            max_answered_tasks=30 - every_attempt_declined,
            clustered_note=(
                "42 answered attempts cluster within at most 12 of 30 core30 tasks "
                "(4 attempts/task); per-task answered outcomes are unavailable in "
                "frontier.json, so an iid binomial Wilson interval on n=42 would "
                "understate uncertainty."
            ),
        ),
        "core150_claude_opus": _opus_split_summary(
            frontier_payload["core150"],
            opus_meta["core150"],
            total_source_key="tasks",
            total_output_key="episodes",
            answered_output_key="answered_episodes",
            unit_of_analysis="core150_task",
        ),
        "high_no_submit_models_core150": [
            {
                "model": row["model"],
                "pass1": row["pass1"],
                "no_submit_rate": row.get("no_submit"),
                "note": row.get("note"),
            }
            for row in frontier_payload["core150"]
            if float(row.get("no_submit", 0.0)) >= 0.25
        ],
    }


def _paired_model_diff(
    rows: list[dict[str, Any]], base_model: str, cand_model: str
) -> dict[str, Any]:
    base_vec = [int(bool(t["solved"][base_model])) for t in rows]
    cand_vec = [int(bool(t["solved"][cand_model])) for t in rows]
    return bootstrap_paired_diff_ci(base_vec, cand_vec)


def analyze_attempt1_index(index_payload: dict[str, Any]) -> dict[str, Any]:
    """Compare Qwen3.8-27B + RL 525 vs base on attempt-1 across all 150 core150 tasks."""

    base_key = "Qwen3.8-27B base"
    rl_key = "Qwen3.8-27B + RL 525"
    tasks = list(index_payload["tasks"]) + list(index_payload["tasks150"])
    return {
        "provenance_note": (
            "index.json records the 2026-11-25 attempt-1-of-4 board re-run on core150 "
            "(Qwen3.8-27B + RL 525 = 0.2867 vs base = 0.1267), distinct from "
            "checkpoints.json's 2026-11-24 4-attempt checkpoint eval (pass@1 = 0.3383, "
            "first_attempt = 0.380)."
        ),
        "overall_attempt1_thinking": _paired_model_diff(tasks, base_key, rl_key),
        "overall_attempt1_non_thinking": _paired_model_diff(
            tasks,
            "Qwen3.8-27B base, non-thinking",
            "Qwen3.8-27B + RL 300, non-thinking",
        ),
        "by_tier_attempt1_thinking": {
            tier: _paired_model_diff([t for t in tasks if t["tier"] == tier], base_key, rl_key)
            for tier in ("easy", "medium", "hard")
        },
    }


def _nonempty_lines(path: Path) -> list[str]:
    assert_not_heldout(path)
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _summarize_one_pool(path: Path, by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ids = _nonempty_lines(path)
    matched = [by_id[tid] for tid in ids if tid in by_id]
    tiers, variants = count_tiers_and_variants(matched)
    depths = [int(r["max_depth"]) for r in matched]
    return {
        "pool_ids_count": len(ids),
        "matched_in_curated_train12k": len(matched),
        "tiers": tiers,
        "variants": variants,
        "mean_max_depth": round(sum(depths) / len(depths), 4) if depths else None,
    }


def summarize_training_pools(
    train_tasks: list[dict[str, Any]],
    sweeps_dir: Path,
) -> dict[str, Any]:
    """Compute exact task composition coordinates for the released GRPO sweep pools."""

    by_id = {row["task_id"]: row for row in train_tasks}
    return {
        name: _summarize_one_pool(path, by_id)
        for name in POOL_NAMES
        if (path := sweeps_dir / f"{name}.txt").is_file()
    }


def build_retrospective_bridge(
    *,
    rollouts_dir: Path,
    curated_dir: Path,
    fineenvs_repo_dir: Path,
) -> dict[str, Any]:
    """Build the complete retrospective evidence bridge JSON."""

    assert_directory_excludes_heldout(rollouts_dir)
    assert_directory_excludes_heldout(curated_dir)
    assert_not_heldout(fineenvs_repo_dir)
    checkpoints = read_json(rollouts_dir / "checkpoints.json")
    frontier = read_json(rollouts_dir / "frontier.json")
    index_data = read_json(rollouts_dir / "index.json")
    train_tasks = read_jsonl(curated_dir / "tasks-private" / "train.jsonl")
    sweeps_dir = fineenvs_repo_dir / "09-retroenv" / "train" / "sweeps"

    return {
        "schema_version": "anarres.chemistry.retrospective-bridge.v1",
        "evidence_status": "retrospective_only",
        "heldout_accessed": False,
        "checkpoint_trajectory_summary": summarize_checkpoint_runs(checkpoints),
        "attempt1_paired_bootstrap": analyze_attempt1_index(index_data),
        "frontier_refusal_separation": analyze_frontier_refusals(frontier),
        "released_training_pools": summarize_training_pools(train_tasks, sweeps_dir),
    }
