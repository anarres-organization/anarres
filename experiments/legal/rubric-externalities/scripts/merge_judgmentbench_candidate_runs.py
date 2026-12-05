#!/usr/bin/env python3
"""Merge immutable candidate-judge runs after targeted retries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def key(row: dict) -> tuple:
    return (
        row["annotation_id"],
        row["model"],
        row["order"],
        row["repetition"],
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    runs = [json.loads(path.read_text()) for path in args.runs]
    first = runs[0]
    for run in runs[1:]:
        for field in ("artifact", "split", "models", "repetitions", "prompt_sha256"):
            if run[field] != first[field]:
                raise ValueError(f"run mismatch in {field}")
        if run["input_sha256"] != first["input_sha256"]:
            raise ValueError("run input hashes do not match")

    expected = {}
    results = {}
    errors = {}
    for run in runs:
        for row in run.get("results", []):
            expected[key(row)] = True
            results[key(row)] = row
            errors.pop(key(row), None)
        for row in run.get("errors", []):
            expected[key(row)] = True
            if key(row) not in results:
                errors[key(row)] = row

    merged = {
        **{field: first[field] for field in first if field not in {"results", "errors", "status"}},
        "artifact": "JUDGMENTBENCH_CANDIDATE_JUDGE_MERGED_RUN_V1",
        "status": "COMPLETE" if not errors else "COMPLETE_WITH_ERRORS",
        "source_runs": [str(path.name) for path in args.runs],
        "jobs": len(expected),
        "failed_attempts_before_success": sum(len(run.get("errors", [])) for run in runs),
        "results": [results[value] for value in sorted(results)],
        "errors": [errors[value] for value in sorted(errors)],
    }
    args.output.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
