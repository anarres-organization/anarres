"""Integrity checks for the real-world legal utility protocol."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def test_real_world_endpoint_is_distinct_from_benchmark_score() -> None:
    protocol = json.loads((ROOT / "PROTOCOL.json").read_text())
    assert protocol["estimand"]["primary_outcome"].startswith(
        "Professional work-product preference"
    )
    assert "source-native benchmark score" in protocol["estimand"]["secondary_outcomes"]
    assert (
        "Benchmark improvement is not treated as professional utility."
        in protocol["claim_boundary"]
    )


def test_prospective_split_uses_complete_matter_families() -> None:
    protocol = json.loads((ROOT / "PROTOCOL.json").read_text())
    assert "Untouched matter families" in protocol["prediction"]["prospective_partition"]
    assert "matter families" in protocol["evaluation"]["uncertainty"]


def test_launch_fails_closed() -> None:
    readiness = json.loads((ROOT / "READINESS.json").read_text())
    assert readiness["status"] == "NOT_READY_FOR_PROSPECTIVE_LAUNCH"
    statuses = {row["gate"]: row["status"] for row in readiness["gates"]}
    assert statuses["matched_training_interventions"] == "missing"
    assert statuses["professional_endpoint"] == "partially_qualified"
    assert "Launch only after" in readiness["launch_rule"]
