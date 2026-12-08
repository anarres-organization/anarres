"""Claim-boundary checks for the completed public-evidence exploration."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def test_final_evidence_decisions_preserve_claim_boundaries() -> None:
    record = json.loads((ROOT / "EVIDENCE_DECISIONS.json").read_text())
    assert record["status"] == "PUBLIC_EVIDENCE_EXPLORATION_COMPLETE"
    decisions = {row["id"]: row for row in record["decisions"]}

    prediction = decisions["public_pre_run_prediction"]
    assert prediction["decision"] == "not_supported"

    preference = decisions["lab_overall_preference_effect"]
    assert preference["decision"] == "unresolved"

    mechanism = decisions["lab_selection_mechanism"]
    assert mechanism["decision"] == "mechanism_not_identified"
    assert "per-rollout" in mechanism["evidence"]
