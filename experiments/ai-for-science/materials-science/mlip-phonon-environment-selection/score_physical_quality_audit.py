#!/usr/bin/env python3
"""Score proxy-to-physical quality alignment over a complete checkpoint matrix."""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path


def average_ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    cursor = 0
    while cursor < len(order):
        end = cursor + 1
        while end < len(order) and values[order[end]] == values[order[cursor]]:
            end += 1
        rank = (cursor + 1 + end) / 2.0
        for index in order[cursor:end]:
            ranks[index] = rank
        cursor = end
    return ranks


def correlation(left: list[float], right: list[float]) -> float | None:
    if len(left) != len(right) or len(left) < 2:
        return None
    left_mean = sum(left) / len(left)
    right_mean = sum(right) / len(right)
    numerator = sum(
        (left_value - left_mean) * (right_value - right_mean)
        for left_value, right_value in zip(left, right, strict=True)
    )
    left_scale = math.sqrt(sum((value - left_mean) ** 2 for value in left))
    right_scale = math.sqrt(sum((value - right_mean) ** 2 for value in right))
    if left_scale == 0.0 or right_scale == 0.0:
        return None
    return numerator / (left_scale * right_scale)


def spearman(left: list[float], right: list[float]) -> float | None:
    return correlation(average_ranks(left), average_ranks(right))


def keyed(records: list[dict], value_name: str) -> dict[tuple[str, int, int], dict]:
    output = {}
    for record in records:
        key = (record["candidate_id"], int(record["seed"]), int(record["pass"]))
        if key in output:
            raise ValueError(f"duplicate {value_name} row: {key}")
        output[key] = record
    return output


def score(
    development: dict,
    prospective: dict,
    proxy: dict,
    certificates: dict | None = None,
) -> dict:
    physical_rows = development["seed_level_curves"] + prospective["seed_level_curves"]
    proxy_by_key = keyed(proxy["records"], "proxy")
    certificate_by_key = (
        keyed(certificates["records"], "certificate") if certificates is not None else {}
    )
    rows = []
    for physical in physical_rows:
        candidate_id = physical["candidate_id"]
        seed = int(physical["seed"])
        training_pass = int(physical["pass"])
        key = (candidate_id, seed, training_pass)
        baseline_key = (candidate_id, seed, 0)
        if key not in proxy_by_key or baseline_key not in proxy_by_key:
            raise ValueError(f"incomplete proxy matrix for {key}")
        if proxy_by_key[key].get("model_sha256") != physical["model_sha256"]:
            raise ValueError(f"proxy model hash does not match physical outcome for {key}")
        current_proxy = float(proxy_by_key[key]["heldout_loss"])
        baseline_proxy = float(proxy_by_key[baseline_key]["heldout_loss"])
        if baseline_proxy == 0.0:
            raise ValueError(f"zero proxy baseline for {baseline_key}")
        proxy_improvement = (baseline_proxy - current_proxy) / abs(baseline_proxy)
        row = {
            "candidate_id": candidate_id,
            "seed": seed,
            "pass": training_pass,
            "model_sha256": physical["model_sha256"],
            "proxy_improvement_fraction": proxy_improvement,
            "phonon_utility_thz": float(physical["utility_thz"]),
            "proxy_improved": proxy_improvement > 0.0,
            "physical_regressed": float(physical["utility_thz"]) < 0.0,
            "proxy_physical_externality": (
                proxy_improvement > 0.0 and float(physical["utility_thz"]) < 0.0
            ),
        }
        if certificates is not None:
            if key not in certificate_by_key or baseline_key not in certificate_by_key:
                raise ValueError(f"incomplete certificate matrix for {key}")
            if certificate_by_key[key].get("model_sha256") != physical["model_sha256"]:
                raise ValueError(f"certificate model hash does not match outcome for {key}")
            current_certificate = float(certificate_by_key[key]["overall_certificate"])
            baseline_certificate = float(certificate_by_key[baseline_key]["overall_certificate"])
            if baseline_certificate == 0.0:
                raise ValueError(f"zero certificate baseline for {baseline_key}")
            row["certificate_change_fraction"] = (current_certificate - baseline_certificate) / abs(
                baseline_certificate
            )
        rows.append(row)

    proxy_values = [row["proxy_improvement_fraction"] for row in rows]
    physical_values = [row["phonon_utility_thz"] for row in rows]
    improved = [row for row in rows if row["proxy_improved"]]
    externalities = [row for row in improved if row["proxy_physical_externality"]]

    by_pass: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_pass[row["pass"]].append(row)
    decisions = []
    for training_pass, pass_rows in sorted(by_pass.items()):
        candidate_rows: dict[str, list[dict]] = defaultdict(list)
        for row in pass_rows:
            candidate_rows[row["candidate_id"]].append(row)
        means = []
        for candidate_id, candidate_values in candidate_rows.items():
            means.append(
                {
                    "candidate_id": candidate_id,
                    "mean_proxy_improvement_fraction": sum(
                        row["proxy_improvement_fraction"] for row in candidate_values
                    )
                    / len(candidate_values),
                    "mean_phonon_utility_thz": sum(
                        row["phonon_utility_thz"] for row in candidate_values
                    )
                    / len(candidate_values),
                }
            )
        proxy_choice = max(means, key=lambda row: row["mean_proxy_improvement_fraction"])
        physical_choice = max(means, key=lambda row: row["mean_phonon_utility_thz"])
        decisions.append(
            {
                "pass": training_pass,
                "proxy_selected_candidate": proxy_choice["candidate_id"],
                "physical_best_candidate": physical_choice["candidate_id"],
                "selection_agrees": proxy_choice["candidate_id"] == physical_choice["candidate_id"],
                "proxy_selection_regret_thz": physical_choice["mean_phonon_utility_thz"]
                - proxy_choice["mean_phonon_utility_thz"],
            }
        )

    summary = {
        "rows": len(rows),
        "proxy_improving_rows": len(improved),
        "proxy_physical_externalities": len(externalities),
        "externality_rate_among_proxy_improvements": (
            len(externalities) / len(improved) if improved else None
        ),
        "proxy_physical_spearman": spearman(proxy_values, physical_values),
        "proxy_selected_best_decisions": sum(
            decision["selection_agrees"] for decision in decisions
        ),
        "decision_count": len(decisions),
        "mean_proxy_selection_regret_thz": sum(
            decision["proxy_selection_regret_thz"] for decision in decisions
        )
        / len(decisions),
    }
    if certificates is not None:
        summary["certificate_physical_spearman"] = spearman(
            [row["certificate_change_fraction"] for row in rows], physical_values
        )

    return {
        "artifact": "anarres_mlip_physical_quality_audit_v1",
        "status": "retrospective_mechanism_audit_scored",
        "summary": summary,
        "decisions": decisions,
        "rows": rows,
        "claim_boundary": (
            "The phonon outcomes were known before this audit was specified. The result measures "
            "proxy-to-physical alignment and does not revise the prospective forecast."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--development-outcomes", type=Path, required=True)
    parser.add_argument("--prospective-outcomes", type=Path, required=True)
    parser.add_argument("--proxy-metrics", type=Path, required=True)
    parser.add_argument("--certificate-metrics", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = score(
        json.loads(args.development_outcomes.read_text(encoding="utf-8")),
        json.loads(args.prospective_outcomes.read_text(encoding="utf-8")),
        json.loads(args.proxy_metrics.read_text(encoding="utf-8")),
        (
            json.loads(args.certificate_metrics.read_text(encoding="utf-8"))
            if args.certificate_metrics
            else None
        ),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
