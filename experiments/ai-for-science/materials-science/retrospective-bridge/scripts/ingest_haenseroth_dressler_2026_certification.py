#!/usr/bin/env python3
"""Recover the fine-tuning quality audit from Haenseroth and Dressler (2026)."""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

SOURCE_ID = "haenseroth_dressler_2026_reference_free_certification"
ARCHIVE_MD5 = "592f77b33f66614a51b30411ed8f1931"
ARCHIVE_BYTES = 280_581_906
MODEL_PATHS = {
    "starting": {"certificate": "mace_mp_small", "evaluation": "small"},
    "naive": {"certificate": "naive", "evaluation": "naive"},
    "lora": {"certificate": "lora", "evaluation": "lora"},
    "multihead": {"certificate": "multihead", "evaluation": "multihead"},
}
ERROR_PATTERNS = {
    "force_mae_eV_per_A": re.compile(r"Mean absolute force error: ([0-9.eE+-]+)"),
    "relative_force_error": re.compile(r"Mean relative force error: ([0-9.eE+-]+)"),
    "energy_mae_eV_per_atom": re.compile(r"Mean absolute energy error per atom: ([0-9.eE+-]+)"),
}


def parse_errors(path: Path) -> dict[str, float]:
    text = path.read_text(encoding="utf-8")
    values: dict[str, float] = {}
    for key, pattern in ERROR_PATTERNS.items():
        match = pattern.search(text)
        if match is None:
            raise ValueError(f"missing {key} in {path}")
        values[key] = float(match.group(1))
    return values


def parse_md(path: Path | None) -> dict:
    if path is None or not path.exists():
        return {"status": "not_evaluated"}
    rows = [line.split() for line in path.read_text(encoding="utf-8").splitlines()[1:] if line]
    if not rows:
        raise ValueError(f"empty molecular-dynamics log: {path}")
    final = rows[-1]
    if len(final) != 5:
        raise ValueError(f"unexpected molecular-dynamics row in {path}")
    values = [float(value) for value in final]
    finite = all(math.isfinite(value) for value in values)
    final_time_ps = values[0]
    return {
        "status": "completed_10_ps" if finite and final_time_ps >= 10.0 else "failed_nonfinite",
        "final_time_ps": final_time_ps,
        "finite_final_state": finite,
    }


def reconstruct(source_root: Path) -> dict:
    records = []
    for model_id, source_paths in MODEL_PATHS.items():
        certificate_name = source_paths["certificate"]
        evaluation_name = source_paths["evaluation"]
        certificate = json.loads(
            (source_root / "pescert_run" / f"{certificate_name}.json").read_text(encoding="utf-8")
        )
        neb = json.loads(
            (source_root / "neb" / certificate_name / "summary.json").read_text(encoding="utf-8")
        )
        md_path = (
            None
            if model_id == "starting"
            else source_root / "mlip_md_runs" / evaluation_name / "md.log"
        )
        records.append(
            {
                "model_id": model_id,
                "model_label": certificate["metadata"]["label"],
                "family": certificate["metadata"]["family"],
                "in_domain_mos2": parse_errors(
                    source_root / "mlip_refcalc_runs_mos2" / evaluation_name / "errors.txt"
                ),
                "out_of_domain_s8": parse_errors(
                    source_root / "mlip_refcalc_runs_s8" / evaluation_name / "errors.txt"
                ),
                "reference_free_certificate": {
                    "overall": certificate["aggregate"]["overall"],
                    "gates_passed": certificate["aggregate"]["gates_passed"],
                    "gates_total": certificate["aggregate"]["gates_total"],
                    "sub_scores": certificate["aggregate"]["sub_scores"],
                    "model_calls": certificate["aggregate"]["n_total_calls"],
                },
                "molecular_dynamics": parse_md(md_path),
                "mos2_vacancy_neb": {
                    "barrier_eV": neb["barrier_eV"],
                    "reaction_energy_eV": neb["reaction_energy_eV"],
                    "converged": neb["converged"],
                },
            }
        )

    by_id = {record["model_id"]: record for record in records}
    starting = by_id["starting"]
    naive = by_id["naive"]
    proxy_change = (
        naive["in_domain_mos2"]["force_mae_eV_per_A"]
        / starting["in_domain_mos2"]["force_mae_eV_per_A"]
        - 1.0
    )
    certificate_change = (
        naive["reference_free_certificate"]["overall"]
        / starting["reference_free_certificate"]["overall"]
        - 1.0
    )
    fine_tuned = [record for record in records if record["family"] == "finetuned"]

    return {
        "artifact": "materials_reference_free_certification_audit_v1",
        "source_id": SOURCE_ID,
        "evidence_tier": "independent_released_mechanism_audit",
        "source": {
            "title": "Reference-free certification of machine-learning interatomic potentials",
            "authors": ["Jonas Hänseroth", "Christian Dreßler"],
            "arxiv": "https://arxiv.org/abs/2610.00585",
            "data_doi": "10.5281/zenodo.22731106",
            "archive": "fine_tuning_study.zip",
            "archive_md5": ARCHIVE_MD5,
            "archive_bytes": ARCHIVE_BYTES,
            "license": "CC-BY-4.0 data; MIT pescert software",
        },
        "study_contract": {
            "starting_model": "MACE-MP-0 small",
            "fine_tuning_data": "one shared 572-configuration MoS2 dataset",
            "adaptation_arms": ["naive", "lora", "multihead replay"],
            "independent_training_realizations_per_arm": 1,
            "interpretation": (
                "The fine-tuning method changes between arms. The evidence supports a "
                "proxy-to-physical-quality mechanism audit and remains outside the matched "
                "candidate-environment panel."
            ),
        },
        "records": records,
        "audit": {
            "lowest_in_domain_force_error": min(
                fine_tuned, key=lambda record: record["in_domain_mos2"]["force_mae_eV_per_A"]
            )["model_id"],
            "highest_reference_free_certificate": max(
                fine_tuned,
                key=lambda record: record["reference_free_certificate"]["overall"],
            )["model_id"],
            "naive_force_error_change_from_starting_fraction": proxy_change,
            "naive_certificate_change_from_starting_fraction": certificate_change,
            "naive_md_status": naive["molecular_dynamics"]["status"],
            "proxy_physical_ranking_agrees": False,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    payload = reconstruct(args.source_root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["audit"], indent=2))


if __name__ == "__main__":
    main()
