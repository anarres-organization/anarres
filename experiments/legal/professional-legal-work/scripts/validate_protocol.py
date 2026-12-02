#!/usr/bin/env python3
"""Validate the design-only professional legal work protocol."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text())


def validate() -> None:
    protocol = load("PROTOCOL.json")
    sources = load("SOURCES.json")
    qualification = load("SOURCE_QUALIFICATION.json")
    schema = load("matter-family.schema.json")

    assert protocol["status"] == "DESIGN_ONLY__NO_MATTERS_QUALIFIED__NO_OUTCOMES_COLLECTED"
    assert protocol["execution_authorized"] is False
    assert protocol["protected_outcomes_present"] is False
    assert protocol["outcomes"]["composite_score"] is None
    assert protocol["review"]["canonical_trace_required"] is False
    assert len(protocol["stages"]) == 5
    assert protocol["stages"][0]["name"] == "feasibility bank"
    assert protocol["stages"][-1]["name"] == "training-environment decision"
    assert "matter family" in protocol["analysis_rules"][0]
    assert "never convert" in protocol["analysis_rules"][-1]

    assert sources["matter_sources"] == []
    assert "NOT_YET_QUALIFIED" in sources["status"]
    assert len(sources["sources"]) >= 10
    for source in sources["sources"]:
        assert source["name"]
        assert source["authors"]
        assert source["uri"].startswith("https://")
        assert source["version"]
        assert source["role"]

    assert qualification["status"] == (
        "DEVELOPMENT_SOURCES_QUALIFIED__NO_PROTECTED_MATTER_SOURCE_QUALIFIED"
    )
    assert qualification["execution_authorized"] is False
    assert len(qualification["audits"]) >= 1
    spec = qualification["audits"][0]
    assert len(spec["revision"]) == 40
    assert len(spec["artifact_sha256"]) == 64
    assert spec["observed_rows"] == sum(spec["observed_answer_counts"].values())
    assert "DO_NOT_COPY_OR_REDISTRIBUTE" in spec["disposition"]
    assert "No LICENSE" in spec["license_finding"]
    judgmentbench = qualification["audits"][1]
    assert judgmentbench["observed_components"]["tasks"] == 30
    assert judgmentbench["observed_components"]["human_comparative_judgments"] == 1530
    assert len(judgmentbench["revision"]) == 40
    assert all(len(value) == 64 for value in judgmentbench["artifact_sha256"].values())
    assert "PROTECTED_SET_INELIGIBLE" in judgmentbench["disposition"]
    cocobench = qualification["audits"][2]
    assert cocobench["observed_components"]["tasks"] == 5
    assert cocobench["observed_components"]["supporting_documents"] == 15
    assert len(cocobench["revision"]) == 40
    assert all(len(value) == 64 for value in cocobench["task_sha256"].values())
    assert "PROTECTED_SET_INELIGIBLE" in cocobench["disposition"]
    assert len(qualification["next_source_path"]["candidate_public_authorities"]) >= 3

    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["additionalProperties"] is False
    assert schema["properties"]["status"]["enum"][-1] == "PROTECTED"
    source_required = schema["$defs"]["source_record"]["required"]
    assert source_required == ["uri", "revision", "license", "sha256", "role"]


if __name__ == "__main__":
    validate()
    print("professional legal work protocol: valid")
