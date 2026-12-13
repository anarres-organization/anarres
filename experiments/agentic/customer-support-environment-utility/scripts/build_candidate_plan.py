#!/usr/bin/env python3
"""Build matched customer-support candidate environments from development measurements."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stable_key(namespace: str, task_id: str) -> tuple[str, str]:
    digest = hashlib.sha256(f"{namespace}\0{task_id}".encode()).hexdigest()
    return digest, task_id


def membership_hash(task_ids: list[str]) -> str:
    payload = "\n".join(sorted(task_ids)) + "\n"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def proportional_quotas(task_types: dict[str, str], candidate_size: int) -> dict[str, int]:
    counts = Counter(task_types.values())
    if candidate_size < len(counts):
        raise ValueError("candidate size must retain at least one task from every task family")
    total = len(task_types)
    raw = {name: candidate_size * count / total for name, count in counts.items()}
    quotas = {name: max(1, math.floor(value)) for name, value in raw.items()}
    while sum(quotas.values()) > candidate_size:
        removable = [name for name in quotas if quotas[name] > 1]
        if not removable:
            raise ValueError("candidate size cannot satisfy the family coverage floor")
        name = min(removable, key=lambda item: (raw[item] - quotas[item], item))
        quotas[name] -= 1
    while sum(quotas.values()) < candidate_size:
        available = [name for name in quotas if quotas[name] < counts[name]]
        if not available:
            raise ValueError("candidate quotas exceed the source inventory")
        name = max(available, key=lambda item: (raw[item] - quotas[item], -counts[item], item))
        quotas[name] += 1
    return dict(sorted(quotas.items()))


def stratified_select(records: list[dict], quotas: dict[str, int], rank_key) -> list[str]:
    by_type: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_type[record["task_type"]].append(record)
    selected = []
    for task_type, quota in quotas.items():
        pool = sorted(by_type[task_type], key=rank_key)
        if len(pool) < quota:
            raise ValueError(f"task family {task_type} cannot satisfy its quota")
        selected.extend(record["task_id"] for record in pool[:quota])
    return sorted(selected)


def validate_source_traces(source_traces: dict, protocol: dict, task_ids: set[str]) -> list[dict]:
    if source_traces.get("measurement_id") != "state_bench_customer_support_source_traces_v1":
        raise ValueError("unsupported source-trace measurement")
    if source_traces.get("source_revision") != protocol["source"]["revision"]:
        raise ValueError("source-trace revision differs from the protocol")
    if source_traces.get("domain") != "customer_support" or source_traces.get("split") != "train":
        raise ValueError("source-trace measurement must cover customer-support training tasks")
    if source_traces.get("held_out_task_definitions_read") is not False:
        raise ValueError("source-trace measurement must not read held-out task definitions")
    if source_traces.get("held_out_outcomes_opened") is not False:
        raise ValueError("source-trace measurement must not open held-out outcomes")
    records = source_traces.get("per_task")
    if not isinstance(records, list) or len(records) != len(task_ids):
        raise ValueError("source-trace coverage is incomplete")
    ids = [record.get("task_id") for record in records]
    if set(ids) != task_ids or len(ids) != len(set(ids)):
        raise ValueError("source-trace task identities do not match the starting-agent measurement")
    for record in records:
        tokens = record.get("behavior_tokens")
        if not isinstance(tokens, dict) or not tokens:
            raise ValueError(f"missing behavior tokens for {record.get('task_id')}")
        if any(not isinstance(value, int) or value < 0 for value in tokens.values()):
            raise ValueError(f"invalid behavior-token count for {record.get('task_id')}")
    return records


def trace_vectors(records: list[dict]) -> dict[str, dict[str, float]]:
    document_frequency: Counter[str] = Counter()
    for record in records:
        document_frequency.update(record["behavior_tokens"])
    count = len(records)
    numeric_names = (
        "message_count",
        "assistant_message_count",
        "user_message_count",
        "assistant_content_chars",
        "user_content_chars",
        "tool_call_count",
        "unique_tool_count",
        "tool_transition_count",
        "unique_tool_transition_count",
        "confirmed_mutation_count",
        "preview_call_count",
        "failed_tool_call_count",
    )
    means = {name: sum(float(record[name]) for record in records) / count for name in numeric_names}
    scales = {
        name: math.sqrt(sum((float(record[name]) - means[name]) ** 2 for record in records) / count)
        for name in numeric_names
    }
    vectors: dict[str, dict[str, float]] = {}
    for record in records:
        vector = {
            f"behavior:{token}": (1.0 + math.log(value))
            * (1.0 + math.log((1.0 + count) / (1.0 + document_frequency[token])))
            for token, value in record["behavior_tokens"].items()
            if value > 0
        }
        for name in numeric_names:
            if scales[name] > 0:
                vector[f"numeric:{name}"] = (float(record[name]) - means[name]) / scales[name]
        vectors[record["task_id"]] = vector
    return vectors


def cosine_distance(left: dict[str, float], right: dict[str, float]) -> float:
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if left_norm == 0 or right_norm == 0:
        return 1.0
    shared = set(left).intersection(right)
    similarity = sum(left[key] * right[key] for key in shared) / (left_norm * right_norm)
    return max(0.0, min(2.0, 1.0 - similarity))


def trace_enriched_select(
    records: list[dict], trace_records: list[dict], quotas: dict[str, int]
) -> tuple[list[str], dict[str, dict[str, float]]]:
    """Select a ready seed, then maximize behavior coverage within each task family."""
    by_type: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_type[record["task_type"]].append(record)
    vectors = trace_vectors(trace_records)
    selected: list[str] = []
    for task_type, quota in quotas.items():
        pool = by_type[task_type]
        if len(pool) < quota:
            raise ValueError(f"task family {task_type} cannot satisfy its quota")
        first = max(
            pool,
            key=lambda record: (
                record["completion_signal_density_per_million_output_tokens"],
                record["completion_advantage_mass"],
                record["task_id"],
            ),
        )
        family_selected = [first["task_id"]]
        remaining = {record["task_id"]: record for record in pool if record is not first}
        while len(family_selected) < quota:
            next_id = max(
                remaining,
                key=lambda task_id: (
                    min(
                        cosine_distance(vectors[task_id], vectors[chosen])
                        for chosen in family_selected
                    ),
                    remaining[task_id]["completion_signal_density_per_million_output_tokens"],
                    remaining[task_id]["completion_advantage_mass"],
                    task_id,
                ),
            )
            family_selected.append(next_id)
            del remaining[next_id]
        selected.extend(family_selected)
    return sorted(selected), vectors


def validate_measurement(measurement: dict, protocol: dict) -> list[dict]:
    if measurement.get("measurement_id") != "state_bench_customer_support_starting_agent_v1":
        raise ValueError("unsupported starting-agent measurement")
    if measurement.get("source_revision") != protocol["source"]["revision"]:
        raise ValueError("measurement source revision differs from the protocol")
    if measurement.get("domain") != "customer_support" or measurement.get("split") != "train":
        raise ValueError("candidate construction requires customer-support train measurements")
    summary = measurement["summary"]
    starting_agent = summary.get("starting_agent")
    if not isinstance(starting_agent, dict) or not starting_agent.get("model_name"):
        raise ValueError("measurement lacks one starting-agent identity")
    if summary["task_count"] != protocol["source"]["training_trajectory_count"]:
        raise ValueError("measurement task count differs from the protocol")
    if summary["scored_attempts"] != measurement["expected_attempts"]:
        raise ValueError("candidate construction requires complete scored measurements")
    if sum(summary["invalid_attempts"].values()) != 0:
        raise ValueError("candidate construction refuses infrastructure-invalid measurements")
    records = summary["per_task"]
    if len(records) != summary["task_count"]:
        raise ValueError("per-task measurement coverage is incomplete")
    ids = [record["task_id"] for record in records]
    if len(ids) != len(set(ids)):
        raise ValueError("per-task measurement identities are not unique")
    runs = measurement["requested_runs_per_task"]
    for record in records:
        if record["scored_attempts"] != runs:
            raise ValueError(f"incomplete repeated measurement for {record['task_id']}")
        if not record.get("task_type"):
            raise ValueError(f"missing task family for {record['task_id']}")
        if record.get("success_rate") is None:
            raise ValueError(f"missing success rate for {record['task_id']}")
        if record.get("output_tokens") is None or record["output_tokens"] <= 0:
            raise ValueError(f"incomplete output-token accounting for {record['task_id']}")
        if record.get("completion_signal_density_per_million_output_tokens") is None:
            raise ValueError(f"missing signal density for {record['task_id']}")
    mixed_by_family = Counter(record["task_type"] for record in records if record["mixed_outcomes"])
    missing_signal = sorted(set(record["task_type"] for record in records) - set(mixed_by_family))
    if missing_signal:
        raise ValueError(
            "starting-agent measurement has no mixed-outcome task in family: "
            + ", ".join(missing_signal)
        )
    return records


def candidate_summary(
    task_ids: list[str],
    by_id: dict[str, dict],
    trace_by_id: dict[str, dict] | None = None,
    vectors: dict[str, dict[str, float]] | None = None,
) -> dict:
    records = [by_id[task_id] for task_id in task_ids]
    total_mass = sum(record["completion_advantage_mass"] for record in records)
    total_tokens = sum(record["output_tokens"] for record in records)
    squared_mass = sum(record["completion_advantage_mass"] ** 2 for record in records)
    coverage = total_mass * total_mass / (len(records) * squared_mass) if squared_mass > 0 else 0.0
    result = {
        "count": len(task_ids),
        "task_ids": sorted(task_ids),
        "membership_sha256": membership_hash(task_ids),
        "task_family_counts": dict(
            sorted(Counter(record["task_type"] for record in records).items())
        ),
        "starting_agent_success_rate": sum(record["success_rate"] for record in records)
        / len(records),
        "mixed_task_count": sum(bool(record["mixed_outcomes"]) for record in records),
        "completion_advantage_mass": total_mass,
        "completion_signal_density_per_million_output_tokens": (
            1_000_000.0 * total_mass / total_tokens
        ),
        "completion_signal_effective_task_coverage": coverage,
    }
    if trace_by_id is not None and vectors is not None:
        pairs = [
            cosine_distance(vectors[left], vectors[right])
            for position, left in enumerate(task_ids)
            for right in task_ids[position + 1 :]
        ]
        result["source_trace_behavior_coverage"] = {
            "mean_pairwise_cosine_distance": sum(pairs) / len(pairs) if pairs else 0.0,
            "unique_tools": sorted(
                {tool for task_id in task_ids for tool in trace_by_id[task_id].get("tools", {})}
            ),
            "confirmed_mutation_count": sum(
                trace_by_id[task_id]["confirmed_mutation_count"] for task_id in task_ids
            ),
            "preview_call_count": sum(
                trace_by_id[task_id]["preview_call_count"] for task_id in task_ids
            ),
            "failed_tool_call_count": sum(
                trace_by_id[task_id]["failed_tool_call_count"] for task_id in task_ids
            ),
        }
    return result


def build_plan(
    measurement: dict,
    protocol: dict,
    candidate_size: int,
    random_seed: int,
    source_traces: dict | None = None,
) -> dict:
    records = validate_measurement(measurement, protocol)
    starting_agent = measurement["summary"]["starting_agent"]
    if candidate_size <= 0 or candidate_size >= len(records):
        raise ValueError("candidate size must be positive and smaller than the source pool")
    by_id = {record["task_id"]: record for record in records}
    task_types = {record["task_id"]: record["task_type"] for record in records}
    quotas = proportional_quotas(task_types, candidate_size)

    source_proportional = stratified_select(
        records,
        quotas,
        lambda record: stable_key("source-proportional-v1", record["task_id"]),
    )
    deterministic_random = sorted(
        records,
        key=lambda record: stable_key(f"random-v1:{random_seed}", record["task_id"]),
    )[:candidate_size]
    static_difficulty = stratified_select(
        records,
        quotas,
        lambda record: (abs(record["success_rate"] - 0.5), record["task_id"]),
    )
    policy_relative = stratified_select(
        records,
        quotas,
        lambda record: (
            -record["completion_signal_density_per_million_output_tokens"],
            -record["completion_advantage_mass"],
            record["task_id"],
        ),
    )

    memberships = {
        "source_proportional": source_proportional,
        "deterministic_random": sorted(record["task_id"] for record in deterministic_random),
        "static_difficulty": static_difficulty,
        "policy_relative": policy_relative,
    }
    trace_by_id = None
    vectors = None
    if source_traces is not None:
        trace_records = validate_source_traces(source_traces, protocol, set(by_id))
        trace_by_id = {record["task_id"]: record for record in trace_records}
        trace_enriched, vectors = trace_enriched_select(records, trace_records, quotas)
        memberships["trace_enriched"] = trace_enriched
    candidates = {
        name: candidate_summary(task_ids, by_id, trace_by_id, vectors)
        for name, task_ids in memberships.items()
    }
    membership_hashes = [candidate["membership_sha256"] for candidate in candidates.values()]
    if len(membership_hashes) != len(set(membership_hashes)):
        raise ValueError("candidate construction produced duplicate memberships")
    return {
        "schema_version": 1,
        "study_id": protocol["study_id"],
        "status": "DRAFT_CANDIDATE_PLAN__HELD_OUT_OUTCOMES_UNOPENED",
        "held_out_outcomes_opened": False,
        "candidate_size": candidate_size,
        "random_seed": random_seed,
        "task_family_quotas": quotas,
        "starting_agent": starting_agent,
        "predicted_choice": "trace_enriched" if source_traces is not None else "policy_relative",
        "prediction_basis": (
            "Within each task family, begin with the highest starting-agent signal-density "
            "task, then add the released training traces that contribute the most new "
            "observable behavior."
            if source_traces is not None
            else "Within-family ranking by starting-agent completion-signal density, "
            "with source-proportional family quotas."
        ),
        "candidates": candidates,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--measurement", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--source-traces", type=Path)
    parser.add_argument("--candidate-size", type=int, required=True)
    parser.add_argument("--random-seed", type=int, default=20261119)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise FileExistsError(arguments.output)
    measurement = json.loads(arguments.measurement.read_text(encoding="utf-8"))
    protocol = json.loads(arguments.protocol.read_text(encoding="utf-8"))
    source_traces = (
        json.loads(arguments.source_traces.read_text(encoding="utf-8"))
        if arguments.source_traces is not None
        else None
    )
    result = build_plan(
        measurement,
        protocol,
        arguments.candidate_size,
        arguments.random_seed,
        source_traces,
    )
    result["inputs"] = {
        "measurement_sha256": sha256(arguments.measurement),
        "protocol_sha256": sha256(arguments.protocol),
    }
    if arguments.source_traces is not None:
        result["inputs"]["source_traces_sha256"] = sha256(arguments.source_traces)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "status": result["status"],
                "candidate_size": result["candidate_size"],
                "candidates": list(result["candidates"]),
                "predicted_choice": result["predicted_choice"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
