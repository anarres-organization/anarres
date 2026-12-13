#!/usr/bin/env python3
"""Inspect the claim-bearing materials release without rerunning training."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


def load(name: str) -> dict[str, Any]:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def sha256(name: str) -> str:
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def build_report() -> dict[str, Any]:
    ledger = load("EVIDENCE_LEDGER.json")
    fit = load("AGGREGATE_UTILITY_FIT.json")
    regressions = load("TARGET_REGRESSION_FIT.json")
    score = load("PROSPECTIVE_PREDICTION_SCORE.json")
    audit = load("POST_PROSPECTIVE_AUDIT.json")
    protocol = load("PHYSICAL_QUALITY_AUDIT_PROTOCOL.json")

    require(
        ledger["schema"] == "materials-mlip-environment-selection-evidence-ledger-v1",
        "unexpected evidence-ledger schema",
    )
    claim_ids = [claim["claim_id"] for claim in ledger["claims"]]
    require(len(claim_ids) == len(set(claim_ids)), "claim ids must be unique")
    for claim in ledger["claims"]:
        for artifact in claim["artifacts"]:
            require((ROOT / artifact).is_file(), f"missing evidence artifact: {artifact}")

    expected = score["inputs"]
    require(
        expected["aggregate_utility_fit_sha256"] == sha256("AGGREGATE_UTILITY_FIT.json"),
        "aggregate fit hash drifted",
    )
    require(
        expected["target_regression_fit_sha256"] == sha256("TARGET_REGRESSION_FIT.json"),
        "regression fit hash drifted",
    )
    require(
        expected["prospective_outcomes_sha256"] == sha256("PROSPECTIVE_OUTCOMES.json"),
        "prospective outcomes hash drifted",
    )
    for key, record in protocol["bound_artifacts"].items():
        path = ROOT / record["path"]
        require(path.is_file(), f"missing physical-quality input: {key}")
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == record["sha256"],
            f"physical-quality input hash drifted: {key}",
        )

    development = fit["selected_model"]["cross_validation"]
    prospective = score["aggregate_utility"]
    target_development = next(
        row["metrics"]
        for row in regressions["model_comparison"]
        if row["name"] == regressions["selected_model"]["name"]
    )
    target_prospective = score["target_regressions"]
    baseline_rows = [row for row in score["allocation_baselines"] if row.get("applicable")]
    require(len(baseline_rows) == 4, "unexpected number of applicable allocation baselines")
    require(
        audit["evidence_boundary"]["support_guard_prespecified"] is False,
        "post-test support guard changed evidence tier",
    )

    return {
        "schema": "materials-mlip-environment-selection-release-report-v1",
        "title": ledger["title"],
        "decision_question": ledger["decision_question"],
        "development": {
            "curve_rmse_thz": development["curve_rmse_thz"],
            "pairwise_rank_accuracy": development["pairwise_rank_accuracy"],
            "mean_allocation_regret_thz": development["mean_allocation_regret_thz"],
            "target_regression_roc_auc": target_development["roc_auc"],
        },
        "prospective": {
            "curve_rmse_thz": prospective["curve_rmse_thz"],
            "pairwise_rank_accuracy": prospective["pairwise_rank_accuracy"],
            "best_environment_decisions": int(prospective["best_environment_decisions"]),
            "decision_count": prospective["decision_count"],
            "mean_allocation_regret_thz": prospective["mean_allocation_regret_thz"],
            "target_regression_roc_auc": target_prospective["roc_auc"],
            "applicable_baselines": baseline_rows,
        },
        "boundary": {
            "selected_environment_outside_support": audit["decision_audit"][
                "would_abstain_at_all_budgets"
            ],
            "no_training_best_at_all_budgets": audit["observed_boundary"][
                "no_training_option_best_at_all_budgets"
            ],
            "physical_quality_audit_status": protocol["status"],
        },
        "claims": ledger["claims"],
        "scope": ledger["scope"],
    }


def human_report(report: dict[str, Any]) -> str:
    development = report["development"]
    prospective = report["prospective"]
    lines = [
        report["title"],
        "=" * len(report["title"]),
        report["decision_question"],
        "",
        "Development audit",
        f"  Curve RMSE                 {development['curve_rmse_thz']:.3f} THz",
        f"  Pairwise rank accuracy     {100 * development['pairwise_rank_accuracy']:.1f}%",
        f"  Mean allocation regret     {development['mean_allocation_regret_thz']:.3f} THz",
        f"  Target regression ROC AUC  {development['target_regression_roc_auc']:.3f}",
        "",
        "Untouched prospective test",
        f"  Curve RMSE                 {prospective['curve_rmse_thz']:.3f} THz",
        f"  Pairwise rank accuracy     {100 * prospective['pairwise_rank_accuracy']:.1f}%",
        "  Best-environment choices   "
        f"{prospective['best_environment_decisions']}/{prospective['decision_count']}",
        f"  Mean allocation regret     {prospective['mean_allocation_regret_thz']:.3f} THz",
        f"  Target regression ROC AUC  {prospective['target_regression_roc_auc']:.3f}",
        "",
        "Current boundary",
        "  Learned winner outside development support: yes",
        "  No-training option best at every budget:     yes",
        f"  Physical-quality audit: {report['boundary']['physical_quality_audit_status']}",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = build_report()
    print(json.dumps(report, indent=2) if args.json else human_report(report))


if __name__ == "__main__":
    main()
