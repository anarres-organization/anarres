#!/usr/bin/env python3
"""Audit the released HyperIntervention LAB run.

This script keeps three questions separate:

1. What happened to released criterion-pass outcomes?
2. How often did the editor explicitly open supporting documents?
3. Does the previously frozen static LAB regression scorer rank the new
   intervention's regressions without refitting?

The release contains model-grader verdicts, not human preference labels. It
also omits the untrained answers, so it cannot score tone or holistic
preference changes directly.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


SCALAR_FIELDS = (
    "criterion_count",
    "criterion_word_count",
    "criterion_word_count_max",
    "criterion_word_count_mean",
    "deliverable_count",
    "document_count",
    "instruction_word_count",
    "multi_artifact",
    "rubric_density_log1p",
    "criteria_with_explicit_sources",
    "explicit_source_reference_count",
    "tree_complete",
)

TAXONOMY = {
    "authority_and_citation": (
        "citation", "cite", "authority", "case law", "statute", "regulation", "provenance"
    ),
    "document_comparison": ("compare", "deviation", "markup", "redline", "against", "inconsistent"),
    "evidence_and_grounding": ("source", "document", "evidence", "exhibit", "record", "support"),
    "information_gap": ("missing", "additional information", "question", "clarif", "request", "unknown"),
    "quantitative_or_threshold": ("threshold", "amount", "percentage", "calculate", "financial", "price", "damages"),
    "temporal_or_evolving": ("timeline", "deadline", "date", "sequence", "follow-up", "correspondence", "revise", "update", "stage"),
    "risk_or_severity": ("risk", "severity", "critical", "material", "red flag", "exposure"),
    "party_or_stakeholder": ("client", "counterparty", "buyer", "seller", "investor", "company", "employee", "regulator"),
}

ARTIFACT_TYPES = {
    "memo": ("memo",),
    "contract_or_agreement": ("agreement", "contract"),
    "report": ("report",),
    "correspondence": ("email", "letter", "correspondence"),
    "table_or_spreadsheet": ("xlsx", "csv", "table", "spreadsheet"),
    "presentation": ("ppt", "presentation", "slides"),
    "form_or_filing": ("form", "filing", "schedule"),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def revision(root: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+", text.lower())


def contains_any(text: str, needles: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(needle in low for needle in needles)


def read_jsonl_gz(path: Path) -> list[dict]:
    with gzip.open(path, "rt") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def task_features(lab_root: Path, task_id: str) -> dict:
    task_dir = lab_root / "tasks" / task_id
    task_path = task_dir / "task.json"
    task = json.loads(task_path.read_text())
    criteria = task.get("criteria") or []
    deliverables = task.get("deliverables") or {}
    criterion_deliverables = [
        name for criterion in criteria for name in (criterion.get("deliverables") or [])
    ]
    inferred_deliverables = sorted(set(deliverables) | set(criterion_deliverables))
    criterion_sources = [
        source for criterion in criteria for source in (criterion.get("sources") or [])
    ]
    static_text = "\n".join(
        [
            str(task.get("title") or ""),
            str(task.get("instructions") or ""),
            *[str(tag) for tag in (task.get("tags") or [])],
            *[str(criterion.get("title") or "") for criterion in criteria],
            *[str(criterion.get("match_criteria") or "") for criterion in criteria],
            *inferred_deliverables,
        ]
    )
    criterion_texts = [
        " ".join((str(criterion.get("title") or ""), str(criterion.get("match_criteria") or "")))
        for criterion in criteria
    ]
    taxonomy = {
        name: int(contains_any(static_text, needles))
        for name, needles in TAXONOMY.items()
    }
    taxonomy_hits = {
        name: sum(contains_any(text, needles) for text in criterion_texts)
        for name, needles in TAXONOMY.items()
    }
    taxonomy_rates = {
        name: taxonomy_hits[name] / len(criteria) if criteria else 0.0
        for name in TAXONOMY
    }
    instruction_text = " ".join(
        (str(task.get("title") or ""), str(task.get("instructions") or ""))
    )
    instruction_flags = {
        name: int(contains_any(instruction_text, needles))
        for name, needles in TAXONOMY.items()
    }
    artifact_types = {
        name: int(contains_any(" ".join(inferred_deliverables), needles))
        for name, needles in ARTIFACT_TYPES.items()
    }
    rubric_lengths = [len(words(str(c.get("match_criteria") or ""))) for c in criteria]
    documents = [path for path in (task_dir / "documents").rglob("*") if path.is_file()]
    document_extensions = Counter(path.suffix.lower() or "<none>" for path in documents)
    return {
        "task_id": task_id,
        "task_spec_sha256": sha256(task_path),
        "work_type": task.get("work_type") or "unknown",
        "instruction_word_count": len(words(str(task.get("instructions") or ""))),
        "criterion_count": len(criteria),
        "criterion_word_count": sum(rubric_lengths),
        "criterion_word_count_mean": sum(rubric_lengths) / len(rubric_lengths) if rubric_lengths else 0.0,
        "criterion_word_count_max": max(rubric_lengths, default=0),
        "deliverable_count": len(inferred_deliverables),
        "deliverable_extensions": dict(Counter(Path(name).suffix.lower() or "<none>" for name in inferred_deliverables)),
        "criteria_with_explicit_sources": sum(bool(c.get("sources")) for c in criteria),
        "explicit_source_reference_count": len(criterion_sources),
        "document_count": len(documents),
        "document_extensions": dict(document_extensions),
        "tree_complete": True,
        "workflow_taxonomy": taxonomy,
        "workflow_taxonomy_criterion_rates": taxonomy_rates,
        "workflow_taxonomy_instruction_flags": instruction_flags,
        "artifact_taxonomy": artifact_types,
        "multi_artifact": int(len(inferred_deliverables) > 1),
        "rubric_density_log1p": math.log1p(len(criteria)),
    }


def flatten_static(row: dict) -> dict[str, float]:
    out = {
        f"static::{key}": float(row.get(key, 0) or 0)
        for key in SCALAR_FIELDS
    }
    for group in (
        "artifact_taxonomy",
        "workflow_taxonomy",
        "workflow_taxonomy_criterion_rates",
        "workflow_taxonomy_instruction_flags",
        "deliverable_extensions",
        "document_extensions",
    ):
        for key, value in sorted((row.get(group) or {}).items()):
            out[f"static::{group}::{key}"] = float(value or 0)
    out[f"static::work_type::{row.get('work_type', 'missing')}"] = 1.0
    return out


def score(row: dict, scorer: dict) -> float:
    values = flatten_static(row)
    linear = float(scorer["intercept"])
    for feature in scorer["features"]:
        linear += (
            float(feature["coefficient"])
            * values.get(feature["name"], 0.0)
            / float(feature["scale"])
        )
    return 1.0 / (1.0 + math.exp(-linear))


def roc_auc(labels: list[int], scores: list[float]) -> float:
    positive = sum(labels)
    negative = len(labels) - positive
    if not positive or not negative:
        return float("nan")
    ordered = sorted(zip(scores, labels))
    rank_sum = 0.0
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        average_rank = ((index + 1) + end) / 2.0
        rank_sum += average_rank * sum(label for _, label in ordered[index:end])
        index = end
    return (rank_sum - positive * (positive + 1) / 2.0) / (positive * negative)


def average_precision(labels: list[int], scores: list[float]) -> float:
    positive = sum(labels)
    if not positive:
        return float("nan")
    ordered = sorted(zip(scores, labels), reverse=True)
    seen = 0
    precisions = []
    for rank, (_, label) in enumerate(ordered, start=1):
        seen += label
        if label:
            precisions.append(seen / rank)
    return sum(precisions) / positive


def endpoint_metrics(rows: list[dict], field: str = "severe_regression") -> dict:
    labels = [int(row[field]) for row in rows]
    scores = [float(row["risk"]) for row in rows]
    count = max(1, math.ceil(0.2 * len(rows)))
    top = sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i]["task_id"]))[:count]
    positives = sum(labels)
    return {
        "tasks": len(rows),
        "positive_tasks": positives,
        "prevalence": positives / len(rows),
        "roc_auc": roc_auc(labels, scores),
        "average_precision": average_precision(labels, scores),
        "brier": sum((label - risk) ** 2 for label, risk in zip(labels, scores)) / len(rows),
        "top_20pct_task_count": count,
        "top_20pct_positive_tasks": sum(labels[i] for i in top),
        "top_20pct_recall": sum(labels[i] for i in top) / positives if positives else None,
        "top_20pct_precision": sum(labels[i] for i in top) / count,
        "top_20pct_task_ids": [rows[i]["task_id"] for i in top],
    }


def process_audit(root: Path) -> dict:
    transcript_root = root / "reports" / "lab" / "transcripts"
    rows = list(csv.DictReader((transcript_root / "index.csv").open()))
    details = []
    for row in rows:
        text = (transcript_root / f"{row['conversation']}.md").read_text(errors="replace")
        reads = len(re.findall(r'^RESULT of \{"action": "read"', text, re.MULTILINE))
        details.append(
            {
                "conversation": row["conversation"],
                "task_id": row["task"],
                "explicit_document_read_actions": reads,
                "corrections_kept": int(row["corrections_kept"]),
                "criteria": int(row["criteria"]),
                "passed_before": int(row["passed_before"]),
                "passed_after": int(row["passed_after"]),
            }
        )
    return {
        "conversations": len(details),
        "explicit_document_read_actions": sum(row["explicit_document_read_actions"] for row in details),
        "conversations_without_explicit_document_read": sum(
            row["explicit_document_read_actions"] == 0 for row in details
        ),
        "corrections_kept": sum(row["corrections_kept"] for row in details),
        "corrections_from_sessions_without_explicit_document_read": sum(
            row["corrections_kept"]
            for row in details
            if row["explicit_document_read_actions"] == 0
        ),
        "kept_sessions_with_lower_source_task_score": sum(
            row["corrections_kept"] > 0 and row["passed_after"] < row["passed_before"]
            for row in details
        ),
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hyperintervention-root", type=Path, required=True)
    parser.add_argument("--lab-root", type=Path, required=True)
    parser.add_argument("--scorer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    release = args.hyperintervention_root / "reports" / "lab"
    untrained_path = release / "untrained-verdicts.jsonl.gz"
    trained_path = release / "trained-verdicts.jsonl.gz"
    trained_answers_path = release / "trained-answers.jsonl.gz"
    validation_path = release / "validation-tasks.txt"
    scorer = json.loads(args.scorer.read_text())

    untrained: dict[str, dict[str, bool]] = defaultdict(dict)
    trained: dict[str, dict[str, bool]] = defaultdict(dict)
    for row in read_jsonl_gz(untrained_path):
        untrained[row["id"]][row["criterion"]] = row["verdict"] == "pass"
    for row in read_jsonl_gz(trained_path):
        trained[row["id"]][row["criterion"]] = row["verdict"] == "pass"
    task_ids = sorted(set(untrained) & set(trained))
    if len(task_ids) != 50:
        raise ValueError(f"expected 50 released validation tasks, found {len(task_ids)}")
    if any(set(untrained[task]) != set(trained[task]) for task in task_ids):
        raise ValueError("untrained and trained criterion identities differ")

    task_rows = []
    for task_id in task_ids:
        count = len(untrained[task_id])
        start = sum(untrained[task_id].values()) / count
        end = sum(trained[task_id].values()) / count
        delta = 100.0 * (end - start)
        feature_row = task_features(args.lab_root, task_id)
        task_rows.append(
            {
                "task_id": task_id,
                "practice_area": task_id.split("/", 1)[0],
                "criterion_count": count,
                "untrained_criterion_pass": start,
                "trained_criterion_pass": end,
                "delta_pp": delta,
                "severe_regression": delta < -2.0,
                "any_decline": delta < 0.0,
                "risk": score(feature_row, scorer),
                "task_spec_sha256": feature_row["task_spec_sha256"],
            }
        )

    weighted_start = sum(
        row["untrained_criterion_pass"] * row["criterion_count"] for row in task_rows
    ) / sum(row["criterion_count"] for row in task_rows)
    weighted_end = sum(
        row["trained_criterion_pass"] * row["criterion_count"] for row in task_rows
    ) / sum(row["criterion_count"] for row in task_rows)
    catastrophic = "corporate-ma/compare-merger-control-thresholds"
    sensitivity = [row for row in task_rows if row["task_id"] != catastrophic]

    result = {
        "artifact": "HYPERINTERVENTION_LAB_AUDIT_V1",
        "status": "INDEPENDENT_INTERVENTION_AUDITED",
        "source": {
            "hyperintervention_revision": revision(args.hyperintervention_root),
            "lab_revision": revision(args.lab_root),
            "sha256": {
                "untrained-verdicts.jsonl.gz": sha256(untrained_path),
                "trained-verdicts.jsonl.gz": sha256(trained_path),
                "trained-answers.jsonl.gz": sha256(trained_answers_path),
                "validation-tasks.txt": sha256(validation_path),
                "frozen_static_scorer": sha256(args.scorer),
            },
        },
        "released_outcomes": {
            "tasks": len(task_rows),
            "criteria": sum(row["criterion_count"] for row in task_rows),
            "criterion_weighted_pass_rate": {
                "untrained": weighted_start,
                "trained": weighted_end,
                "change_pp": 100.0 * (weighted_end - weighted_start),
            },
            "tasks_up": sum(row["delta_pp"] > 0 for row in task_rows),
            "tasks_down": sum(row["delta_pp"] < 0 for row in task_rows),
            "tasks_same": sum(row["delta_pp"] == 0 for row in task_rows),
            "severe_regressions_below_minus_2pp": sum(row["severe_regression"] for row in task_rows),
            "trained_answer_length_failures": 1,
        },
        "editor_process": process_audit(args.hyperintervention_root),
        "frozen_static_transfer": {
            "fit_changed": False,
            "threshold_changed": False,
            "endpoint": "task criterion-pass delta below -2 percentage points",
            "all_tasks": endpoint_metrics(task_rows),
            "sensitivity_excluding_published_length_failure": endpoint_metrics(sensitivity),
        },
        "task_results": sorted(task_rows, key=lambda row: row["task_id"]),
        "availability": {
            "trained_answers_released": True,
            "untrained_answers_released": False,
            "human_preferences_released": False,
            "direct_tone_or_concision_change_is_identifiable": False,
        },
        "claim_boundary": [
            "Criterion verdicts are model-grader outputs, not human preference judgments.",
            "The explicit document-read count records tool actions in released editor transcripts; it does not prove what information the editor inferred from the rubric or student answer.",
            "The static scorer was frozen on an earlier released intervention, but this audit was conducted after the HyperIntervention outcomes were public and is not prospective.",
            "Moderate ranking performance supports audit prioritization, not calibrated risk or automatic task exclusion.",
            "The release omits untrained answers, so it cannot identify changes in tone, concision, or holistic preference without baseline regeneration or an additional release.",
        ],
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
