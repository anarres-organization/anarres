#!/usr/bin/env python3
"""Measure behavior coverage in released STATE-Bench training trajectories.

The output contains no held-out task definitions or outcomes. It records the
observable structure of each released training trajectory so candidate
environments can be compared by behavior coverage as well as starting-agent
readiness.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path
from typing import Any

AUDIT_SPEC = importlib.util.spec_from_file_location(
    "audit_state_bench", Path(__file__).with_name("audit_state_bench.py")
)
AUDIT_MODULE = importlib.util.module_from_spec(AUDIT_SPEC)
assert AUDIT_SPEC.loader is not None
AUDIT_SPEC.loader.exec_module(AUDIT_MODULE)
audit_checkout = AUDIT_MODULE.audit_checkout


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _scalar_status(result: Any) -> str | None:
    if not isinstance(result, dict):
        return None
    for key in ("status", "state", "result"):
        value = result.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return None


def measure_conversation(conversation: list[dict[str, Any]]) -> dict[str, Any]:
    if not conversation or any(not isinstance(message, dict) for message in conversation):
        raise ValueError("conversation must be a non-empty list of objects")

    roles: Counter[str] = Counter()
    tools: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    transitions: Counter[str] = Counter()
    behavior_tokens: Counter[str] = Counter()
    assistant_chars = 0
    user_chars = 0
    confirmed_mutations = 0
    preview_calls = 0
    failed_tool_calls = 0
    tool_sequence: list[str] = []

    for message in conversation:
        role = str(message.get("role") or "unknown").strip().lower()
        roles[role] += 1
        behavior_tokens[f"role:{role}"] += 1
        content = message.get("content")
        content_length = len(content) if isinstance(content, str) else 0
        if role == "assistant":
            assistant_chars += content_length
        elif role == "user" and content != "[TASK_DONE]":
            user_chars += content_length

        calls = message.get("tool_calls")
        if calls is None:
            calls = []
        if not isinstance(calls, list):
            raise ValueError("tool_calls must be a list when present")
        for call in calls:
            if not isinstance(call, dict):
                raise ValueError("tool call must be an object")
            name = str(call.get("name") or "unknown").strip().lower()
            tools[name] += 1
            tool_sequence.append(name)
            behavior_tokens[f"tool:{name}"] += 1
            arguments = call.get("arguments")
            if isinstance(arguments, dict):
                for key in sorted(arguments):
                    behavior_tokens[f"argument:{name}:{key}"] += 1
                if arguments.get("confirm") is True:
                    confirmed_mutations += 1
                    behavior_tokens[f"confirmed:{name}"] += 1
                elif arguments.get("confirm") is False:
                    preview_calls += 1
                    behavior_tokens[f"preview:{name}"] += 1
            result = call.get("result")
            status = _scalar_status(result)
            if status is not None:
                statuses[status] += 1
                behavior_tokens[f"status:{name}:{status}"] += 1
                if status in {"error", "failed", "failure", "invalid", "rejected"}:
                    failed_tool_calls += 1
            if isinstance(result, dict) and result.get("error"):
                failed_tool_calls += int(status not in {"error", "failed", "failure"})
                behavior_tokens[f"error:{name}"] += 1

    for left, right in zip(tool_sequence, tool_sequence[1:], strict=False):
        transition = f"{left}>{right}"
        transitions[transition] += 1
        behavior_tokens[f"transition:{transition}"] += 1

    tool_count = sum(tools.values())
    return {
        "message_count": len(conversation),
        "assistant_message_count": roles["assistant"],
        "user_message_count": roles["user"],
        "assistant_content_chars": assistant_chars,
        "user_content_chars": user_chars,
        "tool_call_count": tool_count,
        "unique_tool_count": len(tools),
        "tool_transition_count": max(0, len(tool_sequence) - 1),
        "unique_tool_transition_count": len(transitions),
        "confirmed_mutation_count": confirmed_mutations,
        "preview_call_count": preview_calls,
        "failed_tool_call_count": failed_tool_calls,
        "tools": dict(sorted(tools.items())),
        "result_statuses": dict(sorted(statuses.items())),
        "behavior_tokens": dict(sorted(behavior_tokens.items())),
    }


def measure_checkout(checkout: Path, expected_revision: str) -> dict[str, Any]:
    if expected_revision != AUDIT_MODULE.EXPECTED_REVISION:
        raise ValueError("revision differs from the qualified STATE-Bench source")
    audit = audit_checkout(checkout)
    split_path = checkout / "state_bench/domains/customer_support/splits/train_test.json"
    split = json.loads(split_path.read_text(encoding="utf-8"))["splits"]
    train_ids = list(split["train"])
    trajectory_root = checkout / "datasets/train_task_trajectories/customer_support"
    records = []
    for task_id in train_ids:
        path = trajectory_root / f"{task_id}.json"
        if not path.exists():
            raise FileNotFoundError(path)
        native = json.loads(path.read_text(encoding="utf-8"))
        record = measure_conversation(native.get("conversation"))
        records.append(
            {
                "task_id": task_id,
                "trajectory_sha256": sha256(path),
                **record,
            }
        )
    if len(records) != 100 or len({row["task_id"] for row in records}) != len(records):
        raise ValueError("expected 100 unique customer-support training trajectories")
    return {
        "schema_version": 1,
        "measurement_id": "state_bench_customer_support_source_traces_v1",
        "source_revision": expected_revision,
        "domain": "customer_support",
        "split": "train",
        "held_out_task_definitions_read": False,
        "held_out_outcomes_opened": False,
        "source_qualification_status": "passed",
        "source_qualification": {
            "training_trajectory_count": audit["training_trajectory_count"],
            "training_trajectories_match_train_split": audit[
                "training_trajectories_match_train_split"
            ],
            "scientific_outcomes_opened": audit["scientific_outcomes_opened"],
        },
        "split_sha256": sha256(split_path),
        "task_count": len(records),
        "per_task": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    result = measure_checkout(args.checkout, args.revision)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": "MEASURED", "task_count": result["task_count"]}, indent=2))


if __name__ == "__main__":
    main()
