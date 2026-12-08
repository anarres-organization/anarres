"""Integrity checks for the LAB reward-length association audit."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def test_training_length_result_has_complete_released_groups() -> None:
    result = json.loads((ROOT / "data" / "training-length-selection-audit.json").read_text())
    overall = result["overall"]
    assert result["status"] == "COMPLETE_ASSOCIATION_AUDIT"
    assert overall["groups"] == 240
    assert overall["reward_and_length_variable_groups"] == 198
    assert overall["rounds"] == 15
    assert overall["rounds_with_positive_mean_correlation"] == 15


def test_reward_length_association_is_reported_with_narrow_boundary() -> None:
    result = json.loads((ROOT / "data" / "training-length-selection-audit.json").read_text())
    overall = result["overall"]
    assert 0.18 < overall["mean_reward_log_length_correlation"] < 0.20
    lower, upper = overall["round_cluster_bootstrap_95_interval"]
    assert 0.15 < lower < upper < 0.23
    assert "length is not a quality judgment" in result["interpretation"]


def test_next_protocol_separates_verification_from_quality() -> None:
    protocol = json.loads((ROOT / "NON_RUBRIC_TRAIT_READOUT_PROTOCOL.json").read_text())
    assert protocol["status"] == "PROTOCOL_FROZEN_BEFORE_NEW_TRAINING_OUTCOMES"
    assert "task_verification" in protocol["pre_update_readouts"]
    assert "professional_quality" in protocol["pre_update_readouts"]
    assert "output length alone" in protocol["prediction"]["baselines"]
    assert "untouched task-family test" in protocol["claim_boundary"][-1]
