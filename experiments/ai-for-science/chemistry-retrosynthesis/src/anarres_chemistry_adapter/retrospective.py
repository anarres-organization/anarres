"""Retrospective evidence bridge over released RetroEnv GRPO and frontier runs."""

from __future__ import annotations

import math
import random
from collections import Counter
from pathlib import Path
from typing import Any

from .source import read_json, read_jsonl

RUN_ORDER = (
    "easy2k-shaped-think-r2",
    "think-mixed-r3",
    "think-mixed-r4",
    "easy2k-shaped-r1",
    "easy2k-shaped-r1-cont",
    "easy2k-shaped-r1-cont3",
)


def wilson_interval(
    successes: float, total: int, z: float = 1.959963984540054
) -> tuple[float, float]:
    """Compute a 95% Wilson score interval for a binomial proportion."""

    if total <= 0:
        raise ValueError("total must be positive")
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
    ge_count = 0
    for _ in range(n_resamples):
        perm_mean = sum(d if rng.random() < 0.5 else -d for d in diffs) / n
        if abs(perm_mean) >= abs(observed) - 1e-12:
            ge_count += 1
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
    lo, hi = wilson_interval(float(peak["pass_at_1"]) * int(peak["tasks"]), int(peak["tasks"]))
    return {
        "run": run_name,
        "pool": run_rows[0]["pool"],
        "thinking": thinking,
        "complete_checkpoints": len(run_rows),
        "baseline_pass_at_1": float(base["pass_at_1"]),
        "baseline_pass_at_4": float(base["pass_at_4"]),
        "peak_step": int(peak["step"]),
        "peak_local_step": int(peak["local_step"]),
        "peak_pass_at_1": float(peak["pass_at_1"]),
        "peak_pass_at_1_ci95_wilson": [lo, hi],
        "peak_pass_at_4": float(peak["pass_at_4"]),
        "peak_utility_pass_at_1": round(float(peak["pass_at_1"]) - float(base["pass_at_1"]), 4),
        "peak_tiers_first_attempt": peak["tiers_first_attempt"],
        "final_step": int(last["step"]),
        "final_pass_at_1": float(last["pass_at_1"]),
        "post_peak_collapse_pass_at_1": round(
            float(last["pass_at_1"]) - float(peak["pass_at_1"]), 4
        ),
    }


def summarize_checkpoint_runs(checkpoints_payload: dict[str, Any]) -> dict[str, Any]:
    """Summarize complete vs incomplete checkpoints and per-run peak vs final collapse."""

    baseline = checkpoints_payload["baseline"]
    rows = checkpoints_payload["checkpoints"]
    complete_rows = [row for row in rows if row.get("complete") is True]
    incomplete_rows = [row for row in rows if row.get("complete") is not True]
    run_summaries = []
    for run_name in RUN_ORDER:
        run_rows = sorted(
            (r for r in complete_rows if r["run"] == run_name),
            key=lambda item: int(item["local_step"]),
        )
        if run_rows:
            run_summaries.append(_summarize_single_run(run_name, run_rows, baseline))
    return {
        "total_checkpoints": len(rows),
        "complete_checkpoints": len(complete_rows),
        "incomplete_checkpoints": len(incomplete_rows),
        "incomplete_checkpoint_ids": [f"{r['run']}/{r['checkpoint']}" for r in incomplete_rows],
        "runs": run_summaries,
    }


def analyze_frontier_refusals(frontier_payload: dict[str, Any]) -> dict[str, Any]:
    """Quantify raw vs refusal-separated scientific pass rates in frontier.json."""

    opus_meta = frontier_payload["opus"]
    c30_opus = next(m for m in frontier_payload["core30"] if m["model"] == "claude-opus-5-5")
    c150_opus = next(m for m in frontier_payload["core150"] if m["model"] == "claude-opus-5-5")

    c30_answered = int(opus_meta["core30"]["answered"])
    c30_solved = int(opus_meta["core30"]["solved_answered"])
    c150_answered = int(opus_meta["core150"]["answered"])
    c150_solved = int(opus_meta["core150"]["solved_answered"])

    return {
        "core30_claude_opus": {
            "attempts": int(c30_opus["attempts"]),
            "declined": int(c30_opus["declined"]),
            "refusal_rate": float(c30_opus["refused"]),
            "raw_pass1": float(c30_opus["pass1"]),
            "answered_attempts": c30_answered,
            "solved_among_answered": c30_solved,
            "scientific_pass1_answered_only": round(c30_solved / c30_answered, 4),
            "scientific_pass1_answered_ci95_wilson": list(
                wilson_interval(c30_solved, c30_answered)
            ),
        },
        "core150_claude_opus": {
            "episodes": int(c150_opus["tasks"]),
            "declined": int(c150_opus["declined"]),
            "refusal_rate": float(c150_opus["refused"]),
            "raw_pass1": float(c150_opus["pass1"]),
            "answered_episodes": c150_answered,
            "solved_among_answered": c150_solved,
            "scientific_pass1_answered_only": round(c150_solved / c150_answered, 4),
            "scientific_pass1_answered_ci95_wilson": list(
                wilson_interval(c150_solved, c150_answered)
            ),
        },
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


def analyze_attempt1_index(index_payload: dict[str, Any]) -> dict[str, Any]:
    """Compare Qwen3.8-27B + RL 525 vs base on attempt-1 across all 150 core150 tasks."""

    base_key = "Qwen3.8-27B base"
    rl_key = "Qwen3.8-27B + RL 525"
    nothink_base_key = "Qwen3.8-27B base, non-thinking"
    nothink_rl_key = "Qwen3.8-27B + RL 300, non-thinking"
    tasks = list(index_payload["tasks"]) + list(index_payload["tasks150"])

    base_vec = [int(bool(t["solved"][base_key])) for t in tasks]
    rl_vec = [int(bool(t["solved"][rl_key])) for t in tasks]
    overall = bootstrap_paired_diff_ci(base_vec, rl_vec)

    nt_base_vec = [int(bool(t["solved"][nothink_base_key])) for t in tasks]
    nt_rl_vec = [int(bool(t["solved"][nothink_rl_key])) for t in tasks]
    overall_nothink = bootstrap_paired_diff_ci(nt_base_vec, nt_rl_vec)

    per_tier: dict[str, Any] = {}
    for tier in ("easy", "medium", "hard"):
        t_base = [int(bool(t["solved"][base_key])) for t in tasks if t["tier"] == tier]
        t_rl = [int(bool(t["solved"][rl_key])) for t in tasks if t["tier"] == tier]
        per_tier[tier] = bootstrap_paired_diff_ci(t_base, t_rl)
    return {
        "provenance_note": (
            "index.json records the 2026-11-25 attempt-1-of-4 board re-run on core150 "
            "(Qwen3.8-27B + RL 525 = 0.2867 vs base = 0.1267), distinct from "
            "checkpoints.json's 2026-11-24 4-attempt checkpoint eval (pass@1 = 0.3383, "
            "first_attempt = 0.380)."
        ),
        "overall_attempt1_thinking": overall,
        "overall_attempt1_non_thinking": overall_nothink,
        "by_tier_attempt1_thinking": per_tier,
    }


def _summarize_one_pool(path: Path, by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ids = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    matched = [by_id[tid] for tid in ids if tid in by_id]
    tiers = Counter(str((r.get("difficulty") or {}).get("tier", "unknown")) for r in matched)
    variants = Counter(str(r.get("variant", "standard")) for r in matched)
    depths = [int(r["max_depth"]) for r in matched]
    return {
        "pool_ids_count": len(ids),
        "matched_in_curated_train12k": len(matched),
        "tiers": dict(sorted(tiers.items())),
        "variants": dict(sorted(variants.items())),
        "mean_max_depth": round(sum(depths) / len(depths), 4) if depths else None,
    }


def summarize_training_pools(
    train_tasks: list[dict[str, Any]],
    sweeps_dir: Path,
) -> dict[str, Any]:
    """Compute exact task composition coordinates for the released GRPO sweep pools."""

    by_id = {row["task_id"]: row for row in train_tasks}
    pool_names = (
        "train-easy2k",
        "train-mixed2k",
        "train-mixed-fresh",
        "train-easy2k-after-r1",
        "train-easy2k-after-cont",
    )
    summaries: dict[str, Any] = {}
    for name in pool_names:
        path = sweeps_dir / f"{name}.txt"
        if path.is_file():
            summaries[name] = _summarize_one_pool(path, by_id)
    return summaries


def build_retrospective_bridge(
    *,
    rollouts_dir: Path,
    curated_dir: Path,
    fineenvs_repo_dir: Path,
) -> dict[str, Any]:
    """Build the complete retrospective evidence bridge JSON."""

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
