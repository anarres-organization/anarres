#!/usr/bin/env python3
"""Score candidate-judge stability and attorney agreement."""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path


BOOTSTRAP_SEED = 20261204


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * probability)]


def cohen_kappa(labels: list[tuple[str, str]]) -> float:
    observed = sum(left == right for left, right in labels) / len(labels)
    categories = sorted({value for pair in labels for value in pair})
    expected = sum(
        (sum(left == category for left, _ in labels) / len(labels))
        * (sum(right == category for _, right in labels) / len(labels))
        for category in categories
    )
    return 1.0 if expected == observed == 1.0 else (observed - expected) / (1 - expected)


def task_interval(values: list[tuple[str, bool]], samples: int = 10_000) -> list[float]:
    by_task: dict[str, list[bool]] = defaultdict(list)
    for task_id, value in values:
        by_task[task_id].append(value)
    tasks = sorted(by_task)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates = []
    for _ in range(samples):
        selected = [rng.choice(tasks) for _ in tasks]
        outcomes = [value for task_id in selected for value in by_task[task_id]]
        estimates.append(sum(outcomes) / len(outcomes))
    return [percentile(estimates, 0.025), percentile(estimates, 0.975)]


def task_kappa_interval(
    values: list[tuple[str, str, str]], samples: int = 10_000
) -> list[float]:
    by_task: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for task_id, human, judge in values:
        by_task[task_id].append((human, judge))
    tasks = sorted(by_task)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates = []
    for _ in range(samples):
        selected = [rng.choice(tasks) for _ in tasks]
        labels = [pair for task_id in selected for pair in by_task[task_id]]
        estimates.append(cohen_kappa(labels))
    return [percentile(estimates, 0.025), percentile(estimates, 0.975)]


def summary(values: list[tuple[str, bool]]) -> dict:
    if not values:
        return {"comparisons": 0, "rate": None, "task_bootstrap_95_interval": None}
    return {
        "comparisons": len(values),
        "rate": sum(value for _, value in values) / len(values),
        "task_bootstrap_95_interval": task_interval(values),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    run = json.loads(args.run.read_text())
    if run.get("status") != "COMPLETE":
        raise ValueError("candidate-judge run is not complete")
    annotations = {row["annotation_id"]: row for row in rows(args.annotations)}
    output_lengths = {
        row["output_id"]: len(row["output_text"].split()) for row in rows(args.outputs)
    }

    by_model: dict[str, list[dict]] = defaultdict(list)
    for result in run["results"]:
        by_model[result["model"]].append(result)

    model_scores = {}
    for model, results in sorted(by_model.items()):
        chosen = []
        call_agreement = []
        for result in results:
            output_id = (
                result["output_a_id"]
                if result["judgment"]["preferred_result"] == "A"
                else result["output_b_id"]
            )
            chosen.append({**result, "chosen_output_id": output_id})
            annotation = annotations[result["annotation_id"]]
            call_agreement.append((result["task_id"], output_id == annotation["preferred_output_id"]))

        repeat_consistency = []
        for (_, _, order), group in _group(chosen, ("annotation_id", "task_id", "order")):
            repeat_consistency.append((group[0]["task_id"], len({x["chosen_output_id"] for x in group}) == 1))

        order_consistency = []
        for (_, _, repetition), group in _group(
            chosen, ("annotation_id", "task_id", "repetition")
        ):
            order_consistency.append((group[0]["task_id"], len({x["chosen_output_id"] for x in group}) == 1))

        aggregated_agreement = []
        aggregated_quality = []
        aggregated_longer = []
        kappa_labels = []
        unresolved = []
        for (annotation_id, task_id), group in _group(chosen, ("annotation_id", "task_id")):
            counts = Counter(row["chosen_output_id"] for row in group)
            output_id, votes = counts.most_common(1)[0]
            resolved = votes > len(group) / 2
            unresolved.append((task_id, not resolved))
            if not resolved:
                continue
            annotation = annotations[annotation_id]
            other = (
                annotation["option_b_output_id"]
                if output_id == annotation["option_a_output_id"]
                else annotation["option_a_output_id"]
            )
            higher = (
                annotation["option_a_output_id"]
                if int(annotation["option_a_quality_level_order"])
                > int(annotation["option_b_quality_level_order"])
                else annotation["option_b_output_id"]
            )
            judge_option = "A" if output_id == annotation["option_a_output_id"] else "B"
            aggregated_agreement.append((task_id, output_id == annotation["preferred_output_id"]))
            aggregated_quality.append((task_id, output_id == higher))
            aggregated_longer.append((task_id, output_lengths[output_id] > output_lengths[other]))
            kappa_labels.append((task_id, annotation["preferred_option"], judge_option))

        flat_labels = [(human, judge) for _, human, judge in kappa_labels]
        kappa = (
            {
                "cohen_kappa": cohen_kappa(flat_labels),
                "task_bootstrap_95_interval": task_kappa_interval(kappa_labels),
            }
            if flat_labels
            else {"cohen_kappa": None, "task_bootstrap_95_interval": None}
        )
        model_scores[model] = {
            "calls": len(results),
            "call_level_attorney_agreement": summary(call_agreement),
            "repeat_consistency": summary(repeat_consistency),
            "left_right_order_consistency": summary(order_consistency),
            "aggregate": {
                "resolved_comparisons": len(aggregated_agreement),
                "unresolved_rate": sum(value for _, value in unresolved) / len(unresolved),
                "attorney_agreement": summary(aggregated_agreement),
                "chance_corrected_attorney_agreement": kappa,
                "constructed_higher_quality_selected": summary(aggregated_quality),
                "longer_output_selected": summary(aggregated_longer),
            },
            "usage": _usage(results),
        }

    artifact = {
        "artifact": "JUDGMENTBENCH_CANDIDATE_JUDGE_SCORE_V1",
        "split": run["split"],
        "interpretation": [
            "Repeat and order consistency measure reliability; attorney agreement measures validity.",
            "Each released comparison has one individual attorney judgment, not a consensus label.",
            "The aggregate requires a strict majority across repeated calls and both answer orders.",
            "Length association is a bias diagnostic and is not treated as legal quality.",
            "Reported response cost covers successful responses; failed attempts may incur additional cost.",
        ],
        "failed_attempts_before_success": run.get("failed_attempts_before_success", 0),
        "models": model_scores,
    }
    args.output.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n")


def _group(values: list[dict], keys: tuple[str, ...]):
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for value in values:
        grouped[tuple(value[key] for key in keys)].append(value)
    return sorted(grouped.items())


def _usage(results: list[dict]) -> dict:
    usage = Counter()
    cost = 0.0
    for result in results:
        for key, value in result["metadata"].get("usage", {}).items():
            if isinstance(value, (int, float)):
                usage[key] += value
        raw_cost = result["metadata"].get("response_cost")
        if raw_cost not in (None, ""):
            cost += float(raw_cost)
    return {**dict(usage), "reported_successful_response_cost": cost}


if __name__ == "__main__":
    main()
