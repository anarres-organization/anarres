#!/usr/bin/env python3
"""Add starting-like behavior features from JudgmentBench intermediate outputs."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _repeated_ngram_fraction(text: str, size: int = 4) -> float:
    words = re.findall(r"\b\w+\b", text.lower())
    ngrams = [tuple(words[index : index + size]) for index in range(len(words) - size + 1)]
    if not ngrams:
        return 0.0
    return 1.0 - len(set(ngrams)) / len(ngrams)


def _text_features(text: str) -> dict[str, float]:
    lines = text.splitlines()
    words = re.findall(r"\b\w+\b", text)
    organization_markers = sum(
        bool(re.match(r"^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|\|)", line)) for line in lines
    )
    return {
        "word_count": float(len(words)),
        "repeated_4gram_fraction": _repeated_ngram_fraction(text),
        "organization_marker_rate": organization_markers / max(1, len(lines)),
    }


def _load_mappings(path: Path) -> dict[str, dict[str, Any]]:
    result = {}
    for source in sorted(path.glob("task_*.json")):
        record = json.loads(source.read_text(encoding="utf-8"))
        result[record["task_id"]] = record["mapping"]
    return result


def build_features(
    semantic_features_path: Path,
    outputs_path: Path,
    annotations_path: Path,
    item_scores_path: Path,
    packets_path: Path,
    mappings_dir: Path,
) -> dict[str, Any]:
    semantic = json.loads(semantic_features_path.read_text(encoding="utf-8"))
    outputs = _read_csv(outputs_path)
    annotations = _read_csv(annotations_path)
    item_scores = _read_csv(item_scores_path)
    packets = json.loads(packets_path.read_text(encoding="utf-8"))["packets"]
    mappings = _load_mappings(mappings_dir)

    scores_by_annotation: defaultdict[str, dict[str, float]] = defaultdict(dict)
    for row in item_scores:
        scores_by_annotation[row["annotation_id"]][row["rubric_item_id"]] = float(
            row["awarded_points"]
        )
    source_items = {
        item["rubric_item_id"]: item for packet in packets for item in packet["rubric_items"]
    }
    direction = {
        item["rubric_item_id"]: item["direction"]
        for mapping in mappings.values()
        for item in mapping["rubric_items"]
    }

    text_by_task: defaultdict[str, list[dict[str, float]]] = defaultdict(list)
    for row in outputs:
        if row["quality_level"] == "intermediate":
            text_by_task[row["task_id"]].append(_text_features(row["output_text"]))

    annotation_by_task: defaultdict[str, list[dict[str, float]]] = defaultdict(list)
    for row in annotations:
        if row["output_quality_level"] != "intermediate":
            continue
        item_values = scores_by_annotation[row["annotation_id"]]
        required_total = 0.0
        required_missing = 0.0
        penalty_points = 0.0
        for item_id, awarded in item_values.items():
            item_direction = direction[item_id]
            if item_direction == "reward_required_content":
                maximum = max(0.0, float(source_items[item_id]["max_score"]))
                required_total += maximum
                required_missing += max(0.0, maximum - max(0.0, awarded))
            if item_direction in {"penalize_error", "penalize_excess"}:
                penalty_points += abs(min(0.0, awarded))
        annotation_by_task[row["task_id"]].append(
            {
                "rubric_score": float(row["rubric_total_points"]) / float(row["rubric_max_points"]),
                "missing_required_content": required_missing / required_total
                if required_total
                else 0.0,
                "penalty_points": penalty_points,
            }
        )

    tasks = []
    for task in semantic["tasks"]:
        task_id = task["task_id"]
        text_rows = text_by_task[task_id]
        annotation_rows = annotation_by_task[task_id]
        if not text_rows or not annotation_rows:
            raise ValueError(f"Missing intermediate-output evidence for {task_id}")
        features = {
            **task["features"],
            "starting_proxy_rubric_score": mean(row["rubric_score"] for row in annotation_rows),
            "starting_proxy_missing_required_content": mean(
                row["missing_required_content"] for row in annotation_rows
            ),
            "starting_proxy_penalty_points": mean(row["penalty_points"] for row in annotation_rows),
            "starting_proxy_log_word_count": math.log1p(
                mean(row["word_count"] for row in text_rows)
            ),
            "starting_proxy_repeated_4gram_fraction": mean(
                row["repeated_4gram_fraction"] for row in text_rows
            ),
            "starting_proxy_organization_marker_rate": mean(
                row["organization_marker_rate"] for row in text_rows
            ),
        }
        tasks.append({**task, "features": features})

    return {
        "schema_version": 1,
        "status": "STARTING_PROXY_FEATURES_BUILT",
        "independent_unit": "legal task",
        "source_role": (
            "Intermediate constructed outputs provide a development analogue for "
            "starting-policy behavior. They are not checkpoints from a training run."
        ),
        "tasks": tasks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--semantic-features", required=True, type=Path)
    parser.add_argument("--outputs", required=True, type=Path)
    parser.add_argument("--annotations", required=True, type=Path)
    parser.add_argument("--item-scores", required=True, type=Path)
    parser.add_argument("--packets", required=True, type=Path)
    parser.add_argument("--mappings-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_features(
        args.semantic_features,
        args.outputs,
        args.annotations,
        args.item_scores,
        args.packets,
        args.mappings_dir,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
