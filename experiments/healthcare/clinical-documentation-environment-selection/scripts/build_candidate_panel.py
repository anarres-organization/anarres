#!/usr/bin/env python3
"""Build outcome-blind draft candidate memberships from pinned public sources."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path


def stable_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def approximate_tokens(*values: str) -> int:
    return max(1, sum(len(value.split()) for value in values))


def load_mts(root: Path) -> list[dict]:
    path = root / "Main-Dataset" / "MTS-Dialog-TrainingSet.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    target_digests = set()
    for name in (
        "MTS-Dialog-ValidationSet.csv",
        "MTS-Dialog-TestSet-1-MEDIQA-Chat-2023.csv",
        "MTS-Dialog-TestSet-2-MEDIQA-Sum-2023.csv",
    ):
        with (root / "Main-Dataset" / name).open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                target_digests.add(
                    stable_hash(
                        " ".join(row["dialogue"].split())
                        + "\n"
                        + " ".join(row["section_text"].split())
                    )
                )
    unique = {}
    for row in rows:
        digest = stable_hash(
            " ".join(row["dialogue"].split()) + "\n" + " ".join(row["section_text"].split())
        )
        if digest in target_digests:
            continue
        unique.setdefault(
            digest,
            {
                "task_id": f"mts_dialog:train:{row['ID']}",
                "source": "mts_dialog",
                "section": row["section_header"].strip().upper(),
                "approx_tokens": approximate_tokens(row["dialogue"], row["section_text"]),
                "content_sha256": digest,
            },
        )
    return list(unique.values())


def load_aci(root: Path) -> list[dict]:
    path = root / "data" / "challenge_data" / "train.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [
        {
            "task_id": f"aci_bench:train:{row['encounter_id']}",
            "source": "aci_bench",
            "section": "FULL_NOTE",
            "approx_tokens": approximate_tokens(row["dialogue"], row["note"]),
        }
        for row in rows
    ]


def load_measurements(path: Path | None) -> dict[str, dict]:
    if path is None:
        return {}
    records = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            task_id = record.get("task_id")
            if not isinstance(task_id, str) or not task_id or task_id in records:
                raise ValueError(f"{path}:{line_number}: invalid or duplicate task_id")
            if record.get("infrastructure_valid") is not True:
                raise ValueError(
                    f"{path}:{line_number}: invalid infrastructure cannot become a measurement"
                )
            for field in (
                "all_pass_probability",
                "critical_omission_rate",
                "unsupported_fact_rate",
            ):
                value = record.get(field)
                if (
                    not isinstance(value, int | float)
                    or isinstance(value, bool)
                    or not 0 <= float(value) <= 1
                ):
                    raise ValueError(f"{path}:{line_number}: {field} must be between 0 and 1")
            records[task_id] = record
    return records


def cycle_to_budget(ordered: list[dict], budget: int) -> list[dict]:
    if not ordered:
        raise ValueError("candidate source is empty")
    selected = []
    total = 0
    cursor = 0
    while total < budget:
        item = ordered[cursor % len(ordered)]
        selected.append(item)
        total += item["approx_tokens"]
        cursor += 1
    return selected


def section_round_robin(records: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        groups[record["section"]].append(record)
    for values in groups.values():
        values.sort(key=lambda item: stable_hash(item["task_id"]))
    result = []
    cursor = 0
    while any(cursor < len(values) for values in groups.values()):
        for section in sorted(groups):
            if cursor < len(groups[section]):
                result.append(groups[section][cursor])
        cursor += 1
    return result


def mixed_to_budget(
    mts: list[dict], aci: list[dict], budget: int, measurements: dict[str, dict] | None = None
) -> list[dict]:
    quotas = {"mts_dialog": int(budget * 0.75), "aci_bench": budget - int(budget * 0.75)}

    def order(values: list[dict]) -> list[dict]:
        if measurements is None:
            return sorted(values, key=lambda item: stable_hash(item["task_id"]))

        def error_key(item: dict) -> tuple[float, str]:
            measurement = measurements.get(item["task_id"])
            if measurement is None:
                raise ValueError(f"missing starting measurement for {item['task_id']}")
            score = (
                1.0
                - float(measurement["all_pass_probability"])
                + float(measurement["critical_omission_rate"])
                + float(measurement["unsupported_fact_rate"])
            )
            return (-score, stable_hash(item["task_id"]))

        return sorted(values, key=error_key)

    return cycle_to_budget(order(mts), quotas["mts_dialog"]) + cycle_to_budget(
        order(aci), quotas["aci_bench"]
    )


def summarize(candidate_id: str, selected: list[dict], target: int) -> dict:
    counts: dict[str, int] = defaultdict(int)
    sections: dict[str, int] = defaultdict(int)
    for item in selected:
        counts[item["source"]] += 1
        sections[item["section"]] += 1
    membership = [item["task_id"] for item in selected]
    return {
        "candidate_id": candidate_id,
        "target_approx_tokens": target,
        "observed_approx_tokens": sum(item["approx_tokens"] for item in selected),
        "sequence_length": len(selected),
        "unique_tasks": len(set(membership)),
        "source_repetitions": dict(sorted(counts.items())),
        "section_repetitions": dict(sorted(sections.items())),
        "membership": membership,
        "membership_sha256": stable_hash("\n".join(membership)),
    }


def build_panel(
    mts_root: Path, aci_root: Path, target: int, measurements_path: Path | None
) -> dict:
    if target <= 0:
        raise ValueError("target token budget must be positive")
    mts = load_mts(mts_root)
    aci = load_aci(aci_root)
    measurements = load_measurements(measurements_path)
    candidates = {
        "mts_uniform": cycle_to_budget(
            sorted(mts, key=lambda x: stable_hash(x["task_id"])), target
        ),
        "mts_section_balanced": cycle_to_budget(section_round_robin(mts), target),
        "aci_full_note": cycle_to_budget(
            sorted(aci, key=lambda x: stable_hash(x["task_id"])), target
        ),
        "mixed_uniform": mixed_to_budget(mts, aci, target),
    }
    if measurements_path is not None:
        candidates["starting_error_weighted"] = mixed_to_budget(mts, aci, target, measurements)
    return {
        "schema_version": 1,
        "study_id": "clinical_documentation_environment_selection_v1",
        "status": "DRAFT__EXACT_TOKENIZATION_AND_FREEZE_PENDING",
        "candidate_outcomes_opened": False,
        "cost_matching": "approximate whitespace tokens; not sufficient for prospective execution",
        "candidates": {
            name: summarize(name, values, target) for name, values in sorted(candidates.items())
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mts-dialog", type=Path, required=True)
    parser.add_argument("--aci-bench", type=Path, required=True)
    parser.add_argument("--measurements", type=Path)
    parser.add_argument("--target-approx-tokens", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    panel = build_panel(
        args.mts_dialog, args.aci_bench, args.target_approx_tokens, args.measurements
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(panel, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {"status": panel["status"], "candidates": len(panel["candidates"])}, sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
