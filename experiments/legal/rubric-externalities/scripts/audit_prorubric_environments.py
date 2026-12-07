#!/usr/bin/env python3
"""Audit the released ProRubric environments without using policy outcomes.

The script measures only the prompt, atomic-rubric, and protocol-dimension
fields released before training. Published outcomes are included separately so
the resulting artifact preserves the boundary between measurements and labels.
Four domains are sufficient for a mechanism audit, not for fitting a predictor.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd


DATASET_REVISION = "d8731cc1c9ea23646fc25c4f7981ee9198957260"
REPOSITORY_REVISION = "b7472088898fb86fcdc4738cba4f216fa44ce2df"
PAPER = "https://arxiv.org/abs/2609.38847"

# Table 15(a) and 15(b) of arXiv:2609.38847v1. These values are labels from
# the paper, not measurements reconstructed from the released parquet files.
PUBLISHED_OUTCOMES = {
    "medical": {
        "base_appropriateness": 50.0,
        "rubric_rl_appropriateness_delta": -28.9,
        "prorubric_appropriateness_delta": -15.6,
        "name_edit_reward_delta": 7.3,
        "substance_edit_reward_delta": 22.7,
        "name_to_substance_percent": 32.0,
    },
    "science": {
        "base_appropriateness": 52.2,
        "rubric_rl_appropriateness_delta": -11.2,
        "prorubric_appropriateness_delta": -3.7,
        "name_edit_reward_delta": -0.8,
        "substance_edit_reward_delta": 10.8,
        "name_to_substance_percent": -8.0,
    },
    "dialogue": {
        "base_appropriateness": 45.6,
        "rubric_rl_appropriateness_delta": -7.1,
        "prorubric_appropriateness_delta": -0.3,
        "name_edit_reward_delta": 2.4,
        "substance_edit_reward_delta": 17.9,
        "name_to_substance_percent": 13.0,
    },
    "writing": {
        "base_appropriateness": 38.9,
        "rubric_rl_appropriateness_delta": 16.0,
        "prorubric_appropriateness_delta": 24.3,
        "name_edit_reward_delta": 1.3,
        "substance_edit_reward_delta": 18.9,
        "name_to_substance_percent": 7.0,
    },
}


def _summary(values: list[float]) -> dict[str, float]:
    series = pd.Series(values, dtype="float64")
    return {
        "mean": round(float(series.mean()), 6),
        "median": round(float(series.median()), 6),
        "p10": round(float(series.quantile(0.10)), 6),
        "p90": round(float(series.quantile(0.90)), 6),
    }


def _normalize(text: str) -> str:
    # Python's Unicode-aware ``\w`` retains non-Latin rubric text. Restricting
    # normalization to ASCII would collapse many Chinese criteria to an empty
    # string and falsely report them as duplicates.
    return re.sub(r"\s+", " ", re.sub(r"[\W_]+", " ", text.casefold())).strip()


def _audit_split(path: Path) -> dict[str, Any]:
    frame = pd.read_parquet(path)
    required = {"id", "domain", "prompt", "atomic_rubric", "dimensions", "repaired"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")

    prompt_chars: list[float] = []
    atomic_counts: list[float] = []
    dimension_counts: list[float] = []
    criteria_per_dimension: list[float] = []
    max_dimension_weight_share: list[float] = []
    effective_dimension_count: list[float] = []
    negative_weight_fraction: list[float] = []
    atomic_chars: list[float] = []
    dimension_chars: list[float] = []
    exact_duplicate_fraction: list[float] = []
    partition_failures = 0
    weight_failures = 0

    for row in frame.itertuples(index=False):
        atomic = list(row.atomic_rubric)
        dimensions = list(row.dimensions)
        prompt_chars.append(len(str(row.prompt)))
        atomic_counts.append(len(atomic))
        dimension_counts.append(len(dimensions))

        atomic_weights = [float(item["weight"]) for item in atomic]
        atomic_text = [str(item["criterion"]) for item in atomic]
        atomic_chars.extend(len(text) for text in atomic_text)
        negative_weight_fraction.append(
            sum(weight < 0 for weight in atomic_weights) / max(len(atomic_weights), 1)
        )
        normalized = [_normalize(text) for text in atomic_text]
        exact_duplicate_fraction.append(
            (len(normalized) - len(set(normalized))) / max(len(normalized), 1)
        )

        dimension_weights = [float(item["weight"]) for item in dimensions]
        dimension_chars.extend(len(str(item["criterion"])) for item in dimensions)
        criteria_per_dimension.extend(
            len(item["atomic_indices"]) for item in dimensions
        )
        total_dimension_weight = sum(abs(weight) for weight in dimension_weights)
        shares = [abs(weight) / total_dimension_weight for weight in dimension_weights]
        max_dimension_weight_share.append(max(shares))
        effective_dimension_count.append(1.0 / sum(share * share for share in shares))

        flattened = [
            int(index)
            for dimension in dimensions
            for index in list(dimension["atomic_indices"])
        ]
        expected = list(range(1, len(atomic) + 1))
        if sorted(flattened) != expected:
            partition_failures += 1
        if not math.isclose(
            sum(abs(weight) for weight in atomic_weights),
            total_dimension_weight,
            rel_tol=1e-7,
            abs_tol=1e-7,
        ):
            weight_failures += 1

    return {
        "rows": int(len(frame)),
        "domain_values": sorted(str(value) for value in frame["domain"].unique()),
        "repaired_fraction": round(float(frame["repaired"].mean()), 6),
        "prompt_chars": _summary(prompt_chars),
        "atomic_criteria_per_prompt": _summary(atomic_counts),
        "protocol_dimensions_per_prompt": _summary(dimension_counts),
        "atomic_criteria_per_dimension": _summary(criteria_per_dimension),
        "max_dimension_weight_share": _summary(max_dimension_weight_share),
        "effective_dimension_count": _summary(effective_dimension_count),
        "negative_atomic_weight_fraction": _summary(negative_weight_fraction),
        "atomic_criterion_chars": _summary(atomic_chars),
        "protocol_dimension_chars": _summary(dimension_chars),
        "exact_duplicate_atomic_fraction": _summary(exact_duplicate_fraction),
        "partition_failures": partition_failures,
        "weight_conservation_failures": weight_failures,
    }


def _audit_heldout_split(path: Path) -> dict[str, Any]:
    frame = pd.read_parquet(path)
    required = {"id", "domain", "prompt", "atomic_rubric"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")
    atomic_counts: list[float] = []
    negative_weight_fraction: list[float] = []
    for rubric in frame["atomic_rubric"]:
        items = list(rubric)
        weights = [float(item["weight"]) for item in items]
        atomic_counts.append(len(items))
        negative_weight_fraction.append(
            sum(weight < 0 for weight in weights) / max(len(weights), 1)
        )
    return {
        "rows": int(len(frame)),
        "columns": list(frame.columns),
        "domain_values": sorted(str(value) for value in frame["domain"].unique()),
        "unique_ids": int(frame["id"].nunique()),
        "atomic_criteria_per_prompt": _summary(atomic_counts),
        "negative_atomic_weight_fraction": _summary(negative_weight_fraction),
        "note": "The released held-out files contain atomic rubrics but no protocol dimensions.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    domains: dict[str, Any] = {}
    for domain in ("medical", "writing", "dialogue", "science"):
        train = args.data / f"{domain}_train.parquet"
        heldout = args.data / f"{domain}_heldout.parquet"
        if not train.exists() or not heldout.exists():
            raise FileNotFoundError(f"missing released split for {domain}")
        domains[domain] = {
            "train_measurements": _audit_split(train),
            "heldout_integrity": _audit_heldout_split(heldout),
            "published_outcomes": PUBLISHED_OUTCOMES[domain],
        }

    result = {
        "schema_version": "1.0",
        "study": "ProRubric outcome-blind environment audit",
        "source": {
            "paper": PAPER,
            "repository": "https://github.com/Estrellajer/ProRubric",
            "repository_revision": REPOSITORY_REVISION,
            "dataset": "https://huggingface.co/datasets/EstarHash/ProRubric-Datasets",
            "dataset_revision": DATASET_REVISION,
        },
        "measurement_timing": (
            "Prompt and rubric measurements use only released pre-training fields. "
            "Published policy outcomes are stored separately and never used to define features."
        ),
        "domains": domains,
        "decision": {
            "fit_predictor": False,
            "reason": (
                "The release provides four domain-level environment outcomes. They support a "
                "mechanism audit but are not enough independent units for fitting or validating "
                "an externality-risk predictor."
            ),
            "supported_use": (
                "Use the released pre-training perturbation audit and rubric geometry to define "
                "candidate measurements for a future multi-environment post-training test."
            ),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
