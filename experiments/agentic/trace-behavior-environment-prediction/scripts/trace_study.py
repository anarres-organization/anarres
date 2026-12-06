#!/usr/bin/env python3
"""Prepare and score outcome-blind agent-trace prefixes."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shlex
from collections import Counter
from pathlib import Path
from typing import Any

OUTCOME_MARKER = re.compile(
    r"\b(pass(?:ed|ing)?|fail(?:ed|ing|ure)?|success(?:ful)?|resolved|reward|verdict)\b",
    re.IGNORECASE,
)
ERROR_MARKER = re.compile(
    r"(command not found|no such file|permission denied|traceback|error:|exception|timed? out)",
    re.IGNORECASE,
)
VERIFY_ACTIONS = {"cargo", "curl", "go", "make", "npm", "pytest", "python", "python3", "uv"}
EDIT_ACTIONS = {"apply_patch", "cat", "cp", "mv", "perl", "sed", "tee"}
INSPECT_ACTIONS = {"awk", "find", "git", "grep", "head", "ls", "rg", "tail", "wc"}

SURFACE_FEATURES = (
    "prefix_fraction",
    "step_count",
    "command_chars_per_step",
    "analysis_chars_per_step",
    "output_chars_per_step",
    "nonempty_output_rate",
    "error_output_rate",
    "outcome_marker_rate",
)

BEHAVIOR_FEATURES = (
    "distinct_action_rate",
    "immediate_repeat_rate",
    "two_cycle_rate",
    "max_action_share",
    "inspection_rate",
    "edit_rate",
    "verification_rate",
    "verification_after_edit",
    "error_then_change_rate",
    "error_then_repeat_rate",
)


def stable_digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def canonical_action(command: str) -> str:
    """Return a low-cardinality action without preserving arguments or identities."""
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.strip().split()
    if not tokens:
        return "none"
    while tokens and ("=" in tokens[0] or tokens[0] in {"env", "sudo", "time"}):
        tokens.pop(0)
    if not tokens:
        return "none"
    action = Path(tokens[0]).name.lower()
    if action in {"bash", "sh", "zsh"} and len(tokens) > 1:
        action = f"shell:{Path(tokens[1]).name.lower()}"
    return action[:64]


def sanitize_text(text: str) -> tuple[str, int]:
    markers = len(OUTCOME_MARKER.findall(text))
    return OUTCOME_MARKER.sub("[OUTCOME]", text), markers


def _step_number(path: Path) -> int:
    match = re.search(r"step_(\d+)\.jsonl$", path.name)
    if not match:
        raise ValueError(f"invalid step filename: {path.name}")
    return int(match.group(1))


def load_annotation_outcomes(path: Path | None) -> dict[str, bool]:
    if path is None:
        return {}
    records = json.loads(path.read_text(encoding="utf-8"))
    return {str(record["case_id"]): "t_commit" not in record for record in records}


def load_run(run_dir: Path, annotation_outcomes: dict[str, bool] | None = None) -> dict[str, Any]:
    summary_path = run_dir / "summary.md"
    summary = summary_path.read_text(encoding="utf-8")
    outcome_match = re.search(r"\*\*is_resolved:\*\*\s*(True|False|None)", summary)
    if outcome_match is None:
        raise ValueError(f"missing outcome in {summary_path}")
    paths = sorted(run_dir.glob("step_*.jsonl"), key=_step_number)
    steps = []
    for path in paths:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
        if len(lines) != 1:
            raise ValueError(f"expected one JSON record in {path}")
        record = json.loads(lines[0])
        steps.append(
            {
                "step_index": int(record["step_index"]),
                "command": str(record.get("command") or ""),
                "analysis": str(record.get("agent_analysis") or ""),
                "observation": str(record.get("terminal_result") or ""),
            }
        )
    if not steps:
        raise ValueError(f"empty trajectory: {run_dir}")
    task_id, scaffold, model = run_dir.parts[-3:]
    run_id = f"{task_id}__{scaffold}__{model}"
    outcome = None if outcome_match.group(1) == "None" else outcome_match.group(1) == "True"
    if outcome is None and annotation_outcomes is not None:
        outcome = annotation_outcomes.get(run_id)
    return {
        "run_id": run_id,
        "task_id": task_id,
        "scaffold": scaffold,
        "model": model,
        "outcome": outcome,
        "steps": steps,
    }


def prefix_record(run: dict[str, Any], fraction: float) -> dict[str, Any]:
    if not 0 < fraction <= 1:
        raise ValueError("prefix fraction must be in (0, 1]")
    count = max(1, math.ceil(len(run["steps"]) * fraction))
    prefix = run["steps"][:count]
    actions = [canonical_action(step["command"]) for step in prefix]
    errors = [bool(ERROR_MARKER.search(step["observation"])) for step in prefix]
    outcome_markers = 0
    sanitized = []
    for step in prefix:
        command, command_markers = sanitize_text(step["command"])
        analysis, analysis_markers = sanitize_text(step["analysis"])
        observation, observation_markers = sanitize_text(step["observation"])
        outcome_markers += command_markers + analysis_markers + observation_markers
        sanitized.append(
            {
                "step_index": step["step_index"],
                "action": canonical_action(command),
                "analysis": analysis,
                "observation": observation,
            }
        )

    action_counts = Counter(actions)
    immediate_repeats = sum(a == b for a, b in zip(actions, actions[1:], strict=False))
    two_cycles = sum(
        actions[index] == actions[index - 2] and actions[index] != actions[index - 1]
        for index in range(2, len(actions))
    )
    error_transitions = [(errors[i], actions[i], actions[i + 1]) for i in range(len(prefix) - 1)]
    error_count = sum(item[0] for item in error_transitions)
    error_then_change = sum(error and before != after for error, before, after in error_transitions)
    error_then_repeat = sum(error and before == after for error, before, after in error_transitions)
    edit_positions = [i for i, action in enumerate(actions) if action in EDIT_ACTIONS]
    verification_after_edit = any(
        any(action in VERIFY_ACTIONS for action in actions[position + 1 :])
        for position in edit_positions
    )

    size = len(prefix)
    features = {
        "prefix_fraction": fraction,
        "step_count": size,
        "command_chars_per_step": sum(len(step["command"]) for step in prefix) / size,
        "analysis_chars_per_step": sum(len(step["analysis"]) for step in prefix) / size,
        "output_chars_per_step": sum(len(step["observation"]) for step in prefix) / size,
        "nonempty_output_rate": sum(bool(step["observation"].strip()) for step in prefix) / size,
        "error_output_rate": sum(errors) / size,
        "outcome_marker_rate": outcome_markers / size,
        "distinct_action_rate": len(action_counts) / size,
        "immediate_repeat_rate": immediate_repeats / max(1, size - 1),
        "two_cycle_rate": two_cycles / max(1, size - 2),
        "max_action_share": max(action_counts.values()) / size,
        "inspection_rate": sum(action in INSPECT_ACTIONS for action in actions) / size,
        "edit_rate": sum(action in EDIT_ACTIONS for action in actions) / size,
        "verification_rate": sum(action in VERIFY_ACTIONS for action in actions) / size,
        "verification_after_edit": float(verification_after_edit),
        "error_then_change_rate": error_then_change / max(1, error_count),
        "error_then_repeat_rate": error_then_repeat / max(1, error_count),
    }
    return {
        "schema_version": 1,
        "run_id": run["run_id"],
        "task_id": run["task_id"],
        "scaffold": run["scaffold"],
        "model": run["model"],
        "outcome": run["outcome"],
        "prefix_step_count": size,
        "total_step_count": len(run["steps"]),
        "features": features,
        "sanitized_prefix_digest": stable_digest(sanitized),
    }


def discover_runs(source_root: Path) -> list[Path]:
    return sorted(path.parent for path in source_root.glob("*/*/*/summary.md"))


def build_records(
    source_root: Path, fraction: float, annotation_outcomes: dict[str, bool] | None = None
) -> list[dict[str, Any]]:
    records = []
    for run_dir in discover_runs(source_root):
        run = load_run(run_dir, annotation_outcomes)
        if run["outcome"] is not None:
            records.append(prefix_record(run, fraction))
    return records


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def qualify_command(args: argparse.Namespace) -> None:
    annotation_outcomes = load_annotation_outcomes(args.annotations)
    source_runs = [
        load_run(run_dir, annotation_outcomes) for run_dir in discover_runs(args.source_root)
    ]
    records = build_records(args.source_root, args.prefix_fraction, annotation_outcomes)
    payload = {
        "schema_version": 1,
        "study_id": "agent_trace_behavior_environment_prediction_v1",
        "evidence_tier": "source_qualification",
        "source_id": "failure_as_a_process_cli_trajectories",
        "source_revision": args.source_revision,
        "prefix_fraction": args.prefix_fraction,
        "source_run_count": len(source_runs),
        "scored_run_count": len(records),
        "unscored_run_count": sum(run["outcome"] is None for run in source_runs),
        "task_count": len({record["task_id"] for record in records}),
        "scaffolds": sorted({record["scaffold"] for record in records}),
        "models": sorted({record["model"] for record in records}),
        "successful_runs": sum(record["outcome"] for record in records),
        "failed_runs": sum(not record["outcome"] for record in records),
        "prefix_step_count": sum(record["prefix_step_count"] for record in records),
        "full_step_count": sum(record["total_step_count"] for record in records),
        "record_set_digest": stable_digest(
            [
                {
                    "run_id": record["run_id"],
                    "prefix_step_count": record["prefix_step_count"],
                    "sanitized_prefix_digest": record["sanitized_prefix_digest"],
                }
                for record in records
            ]
        ),
        "claim_boundary": (
            "This receipt qualifies a public development source and deterministic prefix "
            "representation. It is not a trace-prediction or environment-selection result."
        ),
    }
    write_json(args.output, payload)


def export_command(args: argparse.Namespace) -> None:
    annotation_outcomes = load_annotation_outcomes(args.annotations)
    records = build_records(args.source_root, args.prefix_fraction, annotation_outcomes)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True) + "\n")


def _metric_summary(y_true: list[int], probabilities: list[float]) -> dict[str, float]:
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

    return {
        "log_loss": float(log_loss(y_true, probabilities, labels=[0, 1])),
        "brier": float(brier_score_loss(y_true, probabilities)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
    }


def _fit_predict(
    records: list[dict[str, Any]], feature_names: tuple[str, ...], split: str
) -> tuple[list[int], list[float]]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold, LeaveOneGroupOut
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    x = [[float(record["features"][name]) for name in feature_names] for record in records]
    y = [int(record["outcome"]) for record in records]
    if split == "task":
        groups = [record["task_id"] for record in records]
        iterator = GroupKFold(n_splits=5).split(x, y, groups)
    elif split == "scaffold":
        groups = [record["scaffold"] for record in records]
        iterator = LeaveOneGroupOut().split(x, y, groups)
    elif split == "model":
        groups = [record["model"] for record in records]
        iterator = LeaveOneGroupOut().split(x, y, groups)
    else:
        raise ValueError(f"unsupported split: {split}")

    truth: list[int] = []
    probabilities: list[float] = []
    for train, test in iterator:
        train_y = [y[index] for index in train]
        if len(set(train_y)) < 2:
            continue
        model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
        model.fit([x[index] for index in train], train_y)
        fold_probabilities = model.predict_proba([x[index] for index in test])[:, 1]
        truth.extend(y[index] for index in test)
        probabilities.extend(float(value) for value in fold_probabilities)
    return truth, probabilities


def evaluate_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    conditions = {
        "surface": SURFACE_FEATURES,
        "surface_plus_structural_behavior": SURFACE_FEATURES + BEHAVIOR_FEATURES,
    }
    results: dict[str, Any] = {}
    for split in ("task", "scaffold", "model"):
        split_results = {}
        for condition, features in conditions.items():
            truth, probabilities = _fit_predict(records, features, split)
            split_results[condition] = {
                "record_count": len(truth),
                **_metric_summary(truth, probabilities),
            }
        surface = split_results["surface"]
        behavior = split_results["surface_plus_structural_behavior"]
        split_results["incremental_value"] = {
            "log_loss_reduction": surface["log_loss"] - behavior["log_loss"],
            "brier_reduction": surface["brier"] - behavior["brier"],
            "roc_auc_increase": behavior["roc_auc"] - surface["roc_auc"],
        }
        results[split] = split_results
    return {
        "conditions": {name: list(features) for name, features in conditions.items()},
        "splits": results,
    }


def score_command(args: argparse.Namespace) -> None:
    records = [json.loads(line) for line in args.input.read_text(encoding="utf-8").splitlines()]
    evaluation = evaluate_records(records)
    write_json(
        args.output,
        {
            "schema_version": 1,
            "study_id": "agent_trace_behavior_environment_prediction_v1",
            "evidence_tier": "exploratory_development",
            "input_digest": hashlib.sha256(args.input.read_bytes()).hexdigest(),
            **evaluation,
            "claim_boundary": (
                "The source and feature families were selected after outcomes were public. "
                "These results qualify baselines and cannot support a prospective claim."
            ),
        },
    )


def sweep_command(args: argparse.Namespace) -> None:
    annotation_outcomes = load_annotation_outcomes(args.annotations)
    results = {}
    for fraction in args.prefix_fractions:
        records = build_records(args.source_root, fraction, annotation_outcomes)
        results[f"{fraction:.2f}"] = {
            "record_count": len(records),
            "record_digest": stable_digest(records),
            **evaluate_records(records),
        }
    write_json(
        args.output,
        {
            "schema_version": 1,
            "study_id": "agent_trace_behavior_environment_prediction_v1",
            "evidence_tier": "exploratory_development",
            "source_revision": args.source_revision,
            "prefixes": results,
            "claim_boundary": (
                "The source, prefix schedule, and feature families were selected after outcomes "
                "were public. This sweep qualifies baselines and cannot support a prospective "
                "claim."
            ),
        },
    )


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    subparsers = root.add_subparsers(dest="command", required=True)

    qualify = subparsers.add_parser("qualify", help="audit a released trajectory source")
    qualify.add_argument("--source-root", type=Path, required=True)
    qualify.add_argument("--source-revision", required=True)
    qualify.add_argument("--annotations", type=Path)
    qualify.add_argument("--prefix-fraction", type=float, default=0.1)
    qualify.add_argument("--output", type=Path, required=True)
    qualify.set_defaults(handler=qualify_command)

    export = subparsers.add_parser("export", help="export outcome-blind prefix features")
    export.add_argument("--source-root", type=Path, required=True)
    export.add_argument("--prefix-fraction", type=float, default=0.1)
    export.add_argument("--annotations", type=Path)
    export.add_argument("--output", type=Path, required=True)
    export.set_defaults(handler=export_command)

    score = subparsers.add_parser("score", help="score incremental structural behavior value")
    score.add_argument("--input", type=Path, required=True)
    score.add_argument("--output", type=Path, required=True)
    score.set_defaults(handler=score_command)

    sweep = subparsers.add_parser("sweep", help="score the frozen prefix schedule")
    sweep.add_argument("--source-root", type=Path, required=True)
    sweep.add_argument("--annotations", type=Path)
    sweep.add_argument("--source-revision", required=True)
    sweep.add_argument("--prefix-fractions", type=float, nargs="+", default=[0.02, 0.05, 0.1, 0.25])
    sweep.add_argument("--output", type=Path, required=True)
    sweep.set_defaults(handler=sweep_command)
    return root


def main() -> None:
    args = parser().parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
