#!/usr/bin/env python3
"""Collect candidate-local E/F/S evaluations into the quality-audit schema."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(manifest_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base = manifest_path.parent
    records = []
    seen = set()
    for entry in manifest["evaluations"]:
        key = (entry["candidate_id"], int(entry["seed"]), int(entry["pass"]))
        if key in seen:
            raise ValueError(f"duplicate evaluation entry: {key}")
        seen.add(key)
    for entry in manifest["evaluations"]:
        key = (entry["candidate_id"], int(entry["seed"]), int(entry["pass"]))
        path = base / entry["path"]
        evaluation = json.loads(path.read_text(encoding="utf-8"))
        if evaluation.get("artifact") != "anarres_mlip_candidate_efs_evaluation_v1":
            raise ValueError(f"unexpected evaluation artifact: {path}")
        if entry.get("sha256") and sha256(path) != entry["sha256"]:
            raise ValueError(f"evaluation hash mismatch: {path}")
        metrics = evaluation["metrics"]
        records.append(
            {
                "candidate_id": key[0],
                "seed": key[1],
                "pass": key[2],
                "evaluation_sha256": sha256(path),
                "dataset_sha256": evaluation["dataset_sha256"],
                "model_sha256": evaluation["model_sha256"],
                "heldout_loss": float(metrics["loss"]),
                "energy_mae_per_atom": float(metrics["energy_mae_per_atom"]),
                "force_mae": float(metrics["force_mae"]),
                "stress_mae_per_atom": float(metrics["stress_mae_per_atom"]),
                "validation_records": int(evaluation["records"]["validation"]),
            }
        )
    return {
        "artifact": "anarres_mlip_physical_quality_proxy_matrix_v1",
        "manifest_sha256": sha256(manifest_path),
        "records": sorted(records, key=lambda row: (row["candidate_id"], row["seed"], row["pass"])),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = collect(args.manifest)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"records": len(result["records"])}, indent=2))


if __name__ == "__main__":
    main()
