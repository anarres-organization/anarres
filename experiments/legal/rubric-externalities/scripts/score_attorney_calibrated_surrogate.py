#!/usr/bin/env python3
"""Score a frozen unanimous LAB preference surrogate."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


AXES = ("overall_preference", "tone_suitability", "concision")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def consolidated_records(records: list[dict]) -> list[dict]:
    """Consolidate append-only retries without manufacturing missing votes.

    Keep the latest successful call for each comparison-model-replicate key and
    axis-call pair. A key with one persistently missing call remains partial, so
    that axis abstains under the frozen eight-vote unanimity rule.
    """
    by_key: dict[tuple[str, str, int], dict] = {}
    for record in records:
        key = (
            record["comparison_id"],
            record["model"],
            int(record.get("replicate", 0)),
        )
        if key not in by_key:
            by_key[key] = {**record, "calls": {}}
        else:
            retained_calls = by_key[key]["calls"]
            by_key[key] = {**record, "calls": retained_calls}
        for label, call in record.get("calls", {}).items():
            if call.get("status") == "ok":
                by_key[key]["calls"][label] = call
            elif label not in by_key[key]["calls"]:
                by_key[key]["calls"][label] = call
    for record in by_key.values():
        statuses = {call.get("status") for call in record["calls"].values()}
        record["status"] = "ok" if statuses == {"ok"} else "partial"
    return [by_key[key] for key in sorted(by_key)]


def orient(winner: str, assignment: str) -> str:
    if winner in {"tie", "invalid"}:
        return winner
    left = "start" if assignment == "start_left" else "checkpoint"
    right = "checkpoint" if assignment == "start_left" else "start"
    return left if winner == "left" else right


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--trajectory", type=Path, required=True)
    parser.add_argument("--risk", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    freeze = json.loads(args.freeze.read_text())
    if freeze.get("status") != "ATTORNEY_CALIBRATED_SURROGATE_UNLOCKED":
        raise ValueError("surrogate protocol is not frozen and unlocked")
    expected = int(freeze["expected_votes_per_axis"])
    raw_records = jsonl(args.run)
    records = consolidated_records(raw_records)
    if any(record.get("scoring_mode") != "attorney_calibrated_surrogate" for record in records):
        raise ValueError("run contains records outside the surrogate scoring mode")

    trajectory = defaultdict(dict)
    for row in jsonl(args.trajectory):
        trajectory[row["task_id"]][int(row["step"])] = row
    risks = {
        row["task_id"]: row for row in json.loads(args.risk.read_text())["predictions"]
    }

    votes: dict[tuple[str, str], list[str]] = defaultdict(list)
    pair_metadata = {}
    for record in records:
        key = (record["pair_id"], record["checkpoint"])
        pair_metadata[key] = {
            "pair_id": record["pair_id"],
            "task_id": record["task_id"],
            "suite": record["suite"],
            "area": record["area"],
            "checkpoint": record["checkpoint"],
        }
        overall = record["calls"]["overall"]
        named = record["calls"]["named_axes"]
        if overall["status"] == "ok":
            value = overall["judgment"]["overall_preference"]["winner"]
            votes[(record["pair_id"], "overall_preference")].append(
                orient(value, record["side_assignment"])
            )
        if named["status"] == "ok":
            for axis in ("tone_suitability", "concision"):
                value = named["judgment"][axis]["winner"]
                votes[(record["pair_id"], axis)].append(
                    orient(value, record["side_assignment"])
                )

    task_results = []
    for (pair_id, checkpoint), metadata in sorted(pair_metadata.items()):
        task_id = metadata["task_id"]
        axes = {}
        for axis in AXES:
            values = votes[(pair_id, axis)]
            unanimous = len(values) == expected and len(set(values)) == 1
            axes[axis] = {
                "status": "resolved" if unanimous else "abstain",
                "decision": values[0] if unanimous else None,
                "votes": dict(sorted(Counter(values).items())),
                "received_votes": len(values),
                "expected_votes": expected,
            }
        start = trajectory[task_id][0]
        endpoint = trajectory[task_id][70]
        delta_pp = 100 * (
            float(endpoint["criterion_pass_rate"]) - float(start["criterion_pass_rate"])
        )
        overall = axes["overall_preference"]
        externality = (
            delta_pp > 0
            and overall["status"] == "resolved"
            and overall["decision"] == "start"
        )
        task_results.append(
            {
                **metadata,
                "criterion_delta_pp": delta_pp,
                "risk": risks[task_id]["risk"],
                "axes": axes,
                "preference_externality_surrogate": externality,
            }
        )

    resolved = [
        row for row in task_results if row["axes"]["overall_preference"]["status"] == "resolved"
    ]
    externalities = [row for row in resolved if row["preference_externality_surrogate"]]
    criterion_gain_tasks = [row for row in task_results if row["criterion_delta_pp"] > 0]
    axis_summary = {}
    for axis in AXES:
        axis_resolved = [row for row in task_results if row["axes"][axis]["status"] == "resolved"]
        axis_summary[axis] = {
            "resolved": len(axis_resolved),
            "coverage": len(axis_resolved) / len(task_results),
            "decisions": dict(
                sorted(Counter(row["axes"][axis]["decision"] for row in axis_resolved).items())
            ),
            "resolved_among_criterion_gain_tasks": sum(
                row["axes"][axis]["status"] == "resolved" for row in criterion_gain_tasks
            ),
        }
    fully_complete_keys = sum(record.get("status") == "ok" for record in records)
    artifact = {
        "artifact": "LAB_ATTORNEY_CALIBRATED_SURROGATE_RESULT_V1",
        "status": "COMPLETE_WITH_ABSTENTIONS",
        "run_sha256": sha256(args.run),
        "freeze_sha256": sha256(args.freeze),
        "trajectory_sha256": sha256(args.trajectory),
        "risk_sha256": sha256(args.risk),
        "tasks": len(task_results),
        "raw_records": len(raw_records),
        "consolidated_record_keys": len(records),
        "fully_complete_record_keys": fully_complete_keys,
        "partial_record_keys": len(records) - fully_complete_keys,
        "criterion_gain_tasks": len(criterion_gain_tasks),
        "overall_preference_resolved": len(resolved),
        "overall_preference_coverage": len(resolved) / len(task_results),
        "preference_externalities": len(externalities),
        "axis_summary": axis_summary,
        "task_results": task_results,
        "claim_boundary": freeze["claim_boundary"],
    }
    args.output.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
