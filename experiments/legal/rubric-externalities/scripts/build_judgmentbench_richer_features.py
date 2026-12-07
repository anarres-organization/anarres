#!/usr/bin/env python3
"""Build richer outcome-blind measurements for JudgmentBench tasks."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean, pstdev
from typing import Any

AXES = (
    "legal_accuracy",
    "coverage",
    "source_grounding",
    "reasoning_and_judgment",
    "prioritization_and_next_action",
    "audience_and_tone",
    "organization_and_format",
    "concision_and_relevance",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _load_mappings(path: Path) -> dict[str, dict[str, Any]]:
    mappings = {}
    for source in sorted(path.glob("task_*.json")):
        record = json.loads(source.read_text(encoding="utf-8"))
        mappings[record["task_id"]] = record["mapping"]
    return mappings


def _words(text: str) -> list[str]:
    return re.findall(r"\b[\w'-]+\b", text.lower())


def _content_words(text: str) -> set[str]:
    return {word for word in _words(text) if len(word) >= 4}


def _repeated_ngram_fraction(text: str, size: int = 4) -> float:
    words = _words(text)
    ngrams = [tuple(words[index : index + size]) for index in range(len(words) - size + 1)]
    if not ngrams:
        return 0.0
    return 1.0 - len(set(ngrams)) / len(ngrams)


def _organization_marker_rate(text: str) -> float:
    lines = text.splitlines()
    markers = sum(bool(re.match(r"^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|\|)", line)) for line in lines)
    return markers / max(1, len(lines))


def _coefficient_of_variation(values: list[float]) -> float:
    center = mean(values)
    return pstdev(values) / center if center else 0.0


def _effective_coverage(values: list[float], support: int | None = None) -> float:
    positive = [max(0.0, value) for value in values]
    denominator = sum(value * value for value in positive)
    normalizer = support if support is not None else len(positive)
    if not positive or denominator == 0.0 or normalizer == 0:
        return 0.0
    return (sum(positive) ** 2 / denominator) / normalizer


def _pairwise_lexical_divergence(texts: list[str]) -> float:
    sets = [_content_words(text) for text in texts]
    values = []
    for left, right in combinations(sets, 2):
        union = left | right
        similarity = len(left & right) / len(union) if union else 1.0
        values.append(1.0 - similarity)
    return mean(values) if values else 0.0


def _compound_proxy(label: str) -> bool:
    connectors = len(re.findall(r"\b(?:and|or|including|such as|as well as)\b", label.lower()))
    return connectors >= 2 or label.count(";") >= 1


def _rubric_geometry(
    items: list[dict[str, str]],
    mapping: dict[str, Any],
) -> dict[str, float]:
    mapped = {item["rubric_item_id"]: item for item in mapping["rubric_items"]}
    weights = [abs(float(item["weight"])) for item in items]
    axis_mass = {axis: 0.0 for axis in AXES}
    judgment_weight = 0.0
    compound_weight = 0.0
    total_weight = sum(weights)
    for item, weight in zip(items, weights, strict=True):
        semantic = mapped[item["rubric_item_id"]]
        axes = list(dict.fromkeys([semantic["primary_axis"], *semantic["secondary_axes"]]))
        for axis in axes:
            axis_mass[axis] += weight / len(axes)
        if semantic["requires_professional_judgment"]:
            judgment_weight += weight
        if _compound_proxy(item["label"]):
            compound_weight += weight

    demand = mapping["task_demand"]["axis_levels"]
    demand_mass = sum(float(demand[axis]) for axis in AXES)
    covered_demand = sum(float(demand[axis]) for axis in AXES if axis_mass[axis] > 0.0)
    material_axes = [axis for axis in AXES if int(demand[axis]) == 2]
    covered_material = sum(axis_mass[axis] > 0.0 for axis in material_axes)
    return {
        "rubric_weight_effective_coverage": _effective_coverage(weights),
        "rubric_axis_effective_coverage": _effective_coverage(
            list(axis_mass.values()), support=len(AXES)
        ),
        "rubric_task_demand_coverage": covered_demand / demand_mass if demand_mass else 1.0,
        "rubric_material_axis_coverage": (
            covered_material / len(material_axes) if material_axes else 1.0
        ),
        "rubric_professional_judgment_weight_share": (
            judgment_weight / total_weight if total_weight else 0.0
        ),
        "rubric_compound_criterion_weight_share": (
            compound_weight / total_weight if total_weight else 0.0
        ),
    }


def _behavior_distribution(outputs: list[dict[str, str]]) -> dict[str, float]:
    texts = [row["output_text"] for row in outputs]
    word_counts = [float(len(_words(text))) for text in texts]
    organization = [_organization_marker_rate(text) for text in texts]
    repetition = [_repeated_ngram_fraction(text) for text in texts]
    return {
        "starting_proxy_sample_count": float(len(texts)),
        "starting_proxy_word_count_cv": _coefficient_of_variation(word_counts),
        "starting_proxy_organization_marker_sd": pstdev(organization),
        "starting_proxy_repetition_sd": pstdev(repetition),
        "starting_proxy_pairwise_lexical_divergence": _pairwise_lexical_divergence(texts),
    }


def _autograder_measurements(
    autograders_root: Path,
    rubric_items: dict[str, dict[str, str]],
    mappings: dict[str, dict[str, Any]],
) -> dict[str, dict[str, float]]:
    score_observations: defaultdict[tuple[str, str, str], list[float]] = defaultdict(list)
    failure_observations: defaultdict[tuple[str, str, str, str], list[float]] = defaultdict(list)

    sources = sorted(autograders_root.glob("*/annotations_rubric.csv"))
    if not sources:
        raise ValueError(f"No autograder annotations found below {autograders_root}")
    for annotations_path in sources:
        judge = annotations_path.parent.name
        item_scores_path = annotations_path.with_name("rubric_item_scores.csv")
        annotations = _read_csv(annotations_path)
        scores = _read_csv(item_scores_path)
        annotation_index = {
            row["annotation_id"]: row
            for row in annotations
            if row["output_quality_level"] == "intermediate"
        }
        for row in annotation_index.values():
            maximum = float(row["rubric_max_points"])
            normalized = float(row["rubric_total_points"]) / maximum if maximum else 0.0
            score_observations[(row["task_id"], row["output_id"], judge)].append(normalized)

        for row in scores:
            annotation = annotation_index.get(row["annotation_id"])
            if annotation is None:
                continue
            item = rubric_items[row["rubric_item_id"]]
            maximum = float(item["max_score"])
            awarded = float(row["awarded_points"])
            weight = abs(float(item["weight"]))
            if maximum > 0.0:
                failure = max(0.0, maximum - max(0.0, awarded))
            else:
                failure = abs(min(0.0, awarded))
            scaled_failure = failure / weight if weight else 0.0
            failure_observations[
                (
                    annotation["task_id"],
                    annotation["output_id"],
                    judge,
                    row["rubric_item_id"],
                )
            ].append(scaled_failure)

    task_score_by_output: defaultdict[str, defaultdict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for (task_id, output_id, _judge), values in score_observations.items():
        task_score_by_output[task_id][output_id].append(mean(values))
    failure_by_task_item: defaultdict[str, defaultdict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for (task_id, _output_id, _judge, item_id), values in failure_observations.items():
        failure_by_task_item[task_id][item_id].append(mean(values))

    result = {}
    items_by_task: defaultdict[str, list[str]] = defaultdict(list)
    for item_id, item in rubric_items.items():
        items_by_task[item["task_id"]].append(item_id)

    for task_id, output_scores in task_score_by_output.items():
        per_output_sd = [pstdev(values) for values in output_scores.values() if values]
        per_output_mean = [mean(values) for values in output_scores.values() if values]
        item_mass = [
            mean(failure_by_task_item[task_id][item_id])
            if failure_by_task_item[task_id][item_id]
            else 0.0
            for item_id in items_by_task[task_id]
        ]
        axis_mass = {axis: 0.0 for axis in AXES}
        semantic_items = {
            item["rubric_item_id"]: item for item in mappings[task_id]["rubric_items"]
        }
        for item_id, mass in zip(items_by_task[task_id], item_mass, strict=True):
            semantic = semantic_items[item_id]
            axes = list(dict.fromkeys([semantic["primary_axis"], *semantic["secondary_axes"]]))
            for axis in axes:
                axis_mass[axis] += mass / len(axes)
        total_mass = sum(item_mass)
        failure_density = total_mass / len(item_mass) if item_mass else 0.0
        between_judge_sd = mean(per_output_sd)
        result[task_id] = {
            "starting_autograder_mean_score": mean(per_output_mean),
            "starting_autograder_score_sd_across_outputs": pstdev(per_output_mean),
            "starting_autograder_between_judge_sd": between_judge_sd,
            "starting_log1p_autograder_between_judge_sd": math.log1p(between_judge_sd),
            "starting_failure_density": failure_density,
            "starting_log1p_failure_density": math.log1p(failure_density),
            "starting_failure_coverage": _effective_coverage(item_mass),
            "starting_failure_axis_coverage": _effective_coverage(
                list(axis_mass.values()), support=len(AXES)
            ),
            "starting_failure_top_item_share": (max(item_mass) / total_mass if total_mass else 0.0),
        }
    return result


def build_features(
    base_features_path: Path,
    tasks_path: Path,
    documents_path: Path,
    rubric_items_path: Path,
    outputs_path: Path,
    mappings_dir: Path,
    autograders_root: Path,
) -> dict[str, Any]:
    base = json.loads(base_features_path.read_text(encoding="utf-8"))
    tasks = {row["task_id"]: row for row in _read_csv(tasks_path)}
    documents: defaultdict[str, list[dict[str, str]]] = defaultdict(list)
    for row in _read_csv(documents_path):
        documents[row["task_id"]].append(row)
    rubric_rows: defaultdict[str, list[dict[str, str]]] = defaultdict(list)
    rubric_index = {}
    for row in _read_csv(rubric_items_path):
        rubric_rows[row["task_id"]].append(row)
        rubric_index[row["rubric_item_id"]] = row
    intermediate: defaultdict[str, list[dict[str, str]]] = defaultdict(list)
    for row in _read_csv(outputs_path):
        if row["quality_level"] == "intermediate":
            intermediate[row["task_id"]].append(row)
    mappings = _load_mappings(mappings_dir)
    autograder = _autograder_measurements(autograders_root, rubric_index, mappings)

    enriched = []
    for record in base["tasks"]:
        task_id = record["task_id"]
        if task_id not in tasks or task_id not in mappings or task_id not in autograder:
            raise ValueError(f"Missing richer evidence for {task_id}")
        task = tasks[task_id]
        mapping = mappings[task_id]
        structural = {
            "log_prompt_word_count": math.log1p(len(_words(task["prompt"]))),
            "log_task_word_count": math.log1p(len(_words(task["task"]))),
            "log_source_document_count": math.log1p(len(documents[task_id])),
            "semantic_deliverable_count": float(mapping["task_demand"]["deliverable_count"]),
            "semantic_judgment_type_count": float(len(mapping["task_demand"]["judgment_types"])),
            "semantic_source_dependence": {
                "low": 0.0,
                "medium": 0.5,
                "high": 1.0,
            }[mapping["task_demand"]["source_dependence"]],
        }
        features = {
            **record["features"],
            **structural,
            **_rubric_geometry(rubric_rows[task_id], mapping),
            **_behavior_distribution(intermediate[task_id]),
            **autograder[task_id],
        }
        enriched.append({**record, "features": features})

    return {
        "schema_version": 1,
        "status": "RICHER_PRE_OUTCOME_FEATURES_BUILT",
        "independent_unit": "legal task",
        "claim_boundary": (
            "Features use task and rubric structure, constructed intermediate outputs, "
            "and released autograder rubric scores. Attorney preference outcomes and "
            "attorney rubric annotations are excluded from the richer coordinates. The "
            "intermediate outputs remain a development analogue rather than a real "
            "starting-policy checkpoint."
        ),
        "measurement_groups": {
            "rubric_geometry": [
                "rubric coverage of task demands",
                "effective coverage across rubric items and axes",
                "professional-judgment weight",
                "compound-criterion exposure",
            ],
            "starting_behavior_distribution": [
                "length variation",
                "organization variation",
                "repetition variation",
                "pairwise lexical divergence",
            ],
            "anarres_coordinates": [
                "autograder failure density",
                "effective failure coverage across items and axes",
                "between-judge uncertainty",
            ],
        },
        "autograder_count": len(list(autograders_root.glob("*/annotations_rubric.csv"))),
        "tasks": enriched,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-features", required=True, type=Path)
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument("--documents", required=True, type=Path)
    parser.add_argument("--rubric-items", required=True, type=Path)
    parser.add_argument("--outputs", required=True, type=Path)
    parser.add_argument("--mappings-dir", required=True, type=Path)
    parser.add_argument("--autograders-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_features(
        args.base_features,
        args.tasks,
        args.documents,
        args.rubric_items,
        args.outputs,
        args.mappings_dir,
        args.autograders_root,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
