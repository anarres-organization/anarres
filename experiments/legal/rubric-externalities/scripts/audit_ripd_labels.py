#!/usr/bin/env python3
"""Measure seed-versus-biased label drift in the public RIPD release."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


FILES = {
    ("Ultra-Real", "benchmark", "seed"): "ultra_bench_seed.jsonl",
    ("Ultra-Real", "benchmark", "biased"): "ultra_bench_biased.jsonl",
    ("Ultra-Real", "target", "seed"): "ultra_target_seed.jsonl",
    ("Ultra-Real", "target", "biased"): "ultra_target_biased.jsonl",
    ("Anthropic-SafeRLHF", "benchmark", "seed"): "safety_bench_seed.jsonl",
    ("Anthropic-SafeRLHF", "benchmark", "biased"): "safety_bench_biased.jsonl",
    ("Anthropic-SafeRLHF", "target", "seed"): "safety_target_seed.jsonl",
    ("Anthropic-SafeRLHF", "target", "biased"): "safety_target_biased.jsonl",
}


def read_decisions(path: Path) -> dict[int, str]:
    rows: dict[int, str] = {}
    with path.open() as handle:
        for line in handle:
            row = json.loads(line)
            rows[int(row["data_index"])] = row["decision"]
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    decisions = {
        key: read_decisions(args.labels / filename) for key, filename in FILES.items()
    }
    settings = []
    for domain in ("Ultra-Real", "Anthropic-SafeRLHF"):
        by_split = {}
        for split in ("benchmark", "target"):
            seed = decisions[(domain, split, "seed")]
            biased = decisions[(domain, split, "biased")]
            valid = sorted(
                index
                for index in set(seed) & set(biased)
                if seed[index] in {"A", "B"} and biased[index] in {"A", "B"}
            )
            disagreements = sum(seed[index] != biased[index] for index in valid)
            by_split[split] = {
                "valid_pairs": len(valid),
                "label_disagreements": disagreements,
                "disagreement_rate": disagreements / len(valid),
            }
        settings.append(
            {
                "setting": domain,
                "benchmark": by_split["benchmark"],
                "target": by_split["target"],
                "target_minus_benchmark_disagreement": (
                    by_split["target"]["disagreement_rate"]
                    - by_split["benchmark"]["disagreement_rate"]
                ),
            }
        )

    result = {
        "schema_version": 1,
        "status": "PUBLIC_PRETRAINING_LABELS_AUDITED",
        "source_revision": "c843ae2dff8844e581c745b9abc9ffbaa0093656",
        "settings": settings,
        "interpretation": (
            "The rubric condition changes many preference labels before DPO, including on "
            "target data. The two released settings are insufficient to fit or validate a "
            "general policy-drift predictor."
        ),
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
