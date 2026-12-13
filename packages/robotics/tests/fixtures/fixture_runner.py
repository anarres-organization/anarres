#!/usr/bin/env python3
"""Deterministic external runner used by robotics adapter conformance tests."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def digest(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))

    records = []
    artifacts = args.output / "artifacts"
    artifacts.mkdir()
    for attempt in plan["attempts"]:
        name = f"{attempt['task_id']}-{attempt['sample_index']}.json"
        artifact = artifacts / name
        artifact.write_text(json.dumps({"identity": attempt}, sort_keys=True) + "\n")
        records.append(
            {
                "schema_version": "anarres.robotics-probe-attempt.v1",
                "plan_sha256": plan["plan_sha256"],
                **attempt,
                "success": attempt["seed"] % 2 == 0,
                "termination": "success" if attempt["seed"] % 2 == 0 else "horizon",
                "truncated": attempt["seed"] % 2 != 0,
                "control_steps": 20 + attempt["sample_index"],
                "simulated_seconds": 2.0,
                "wall_clock_seconds": 0.01,
                "costs": {"control_steps": 20 + attempt["sample_index"]},
                "infrastructure": {"status": "ok", "kind": None, "message": None},
                "artifact": {"path": f"artifacts/{name}", "sha256": digest(artifact)},
            }
        )

    attempts = args.output / "attempts.jsonl"
    attempts.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in records))
    result = {
        "schema_version": "anarres.robotics-policy-runner-result.v1",
        "plan_sha256": plan["plan_sha256"],
        "runner": {"id": "anarres-fixture-runner", "version": "1.0.0"},
        "attempts": {"path": "attempts.jsonl", "sha256": digest(attempts)},
        "attempt_count": len(records),
    }
    (args.output / "result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
