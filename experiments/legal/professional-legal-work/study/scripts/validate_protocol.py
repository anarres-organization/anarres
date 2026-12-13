#!/usr/bin/env python3
"""Validate the design-only minimum sufficient legal benchmark protocol."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text())


def validate() -> None:
    protocol = load("PROTOCOL.json")
    workflow = load("WORKFLOW_MAP.json")
    sources = load("SOURCES.json")
    qualification = load("SOURCE_QUALIFICATION.json")
    jurisdiction = load("JURISDICTION_SELECTION.json")
    family_plan = load("CASE_FAMILY_PLAN.json")
    data_plan = load("DATA_PLAN.json")
    decision_sources = load("DECISION_SOURCE_MAP.json")
    matter_schema = load("matter-family.schema.json")
    workflow_schema = load("workflow-map.schema.json")

    assert protocol["schema_version"] == 2
    assert protocol["study_id"] == "minimum_sufficient_legal_benchmark_v1"
    assert "NO_OUTCOMES_COLLECTED" in protocol["status"]
    assert protocol["execution_authorized"] is False
    assert protocol["protected_outcomes_present"] is False
    assert protocol["outcomes"]["composite_score"] is None
    assert protocol["review"]["canonical_trace_required"] is False
    assert protocol["candidate_scope"]["first_issue_family"] == "voluntary leaving"
    assert protocol["candidate_scope"]["first_narrow_branch"] == "leaving for other work"
    assert protocol["jurisdiction_selection"]["selected"] == "California"
    assert protocol["jurisdiction_selection"]["artifact"] == "JURISDICTION_SELECTION.json"
    assert protocol["case_family_plan"]["artifact"] == "CASE_FAMILY_PLAN.json"
    assert protocol["pilot_scope"]["artifact"] == "PILOT_SCOPE.md"
    assert protocol["data_plan"]["artifact"] == "DATA_PLAN.json"
    assert (ROOT / protocol["pilot_scope"]["artifact"]).is_file()
    assert (ROOT / protocol["data_plan"]["artifact"]).is_file()
    assert protocol["practitioner_review"]["artifact"] == "REVIEW_GUIDE.md"
    assert (ROOT / protocol["practitioner_review"]["artifact"]).is_file()
    assert len(protocol["practitioner_review"]["required_outputs"]) == 6
    assert len(protocol["stages"]) == 5
    assert protocol["stages"][0]["name"] == "workflow map"
    assert protocol["stages"][3]["name"] == "protected transfer test"
    assert protocol["stages"][-1]["name"] == "training-environment extension"
    assert "matter family" in protocol["analysis_rules"][0]
    assert "never convert" in protocol["analysis_rules"][-1]
    assert "high-severity" in protocol["benchmark_reduction"]["forbidden_shortcut"]

    assert "NO_CASES_OR_OUTCOMES_COLLECTED" in data_plan["status"]
    assert data_plan["initial_construction_target"]["development_base_families"] == 8
    assert data_plan["initial_construction_target"]["development_matters"] == 40
    assert data_plan["initial_construction_target"]["protected_base_families_minimum"] == 4
    assert data_plan["initial_construction_target"]["protected_matters_minimum"] == 20
    assert data_plan["system_design"]["minimum_fixed_system_configurations"] == 4
    assert data_plan["system_design"]["development_runs_per_system_matter"] == 3
    assert data_plan["system_design"]["planned_development_outputs"] == 480
    assert data_plan["execution_authorized"] is False
    assert data_plan["protected_outcomes_present"] is False
    protected_layers = [
        layer for layer in data_plan["data_layers"] if layer["protected_eligible"]
    ]
    assert {layer["layer"] for layer in protected_layers} == {
        "original_protected_families",
        "model_outputs_and_reviews",
    }

    assert workflow["status"] == "SOURCE_GROUNDED_DRAFT"
    assert workflow["review"]["completed"] is False
    assert workflow["scope"]["jurisdiction"].startswith("California source-development draft")
    assert len(workflow["nodes"]) == 5
    node_ids = [node["node_id"] for node in workflow["nodes"]]
    assert len(node_ids) == len(set(node_ids))
    assert node_ids[0] == "issue_assignment"
    assert node_ids[-1] == "document_determination"
    source_ids = {source["source_id"] for source in workflow["source_refs"]}
    for node in workflow["nodes"]:
        assert node["inputs"]
        assert node["outputs"]
        assert node["failure_modes"]
        assert set(node["source_refs"]) <= source_ids
        assert set(node["next_nodes"]) <= set(node_ids)
    assert workflow["issue_families"][0]["issue_id"] == "voluntary_leaving"
    assert workflow["issue_families"][0]["selected_branch"]["guide_section"] == "VQ 365"
    assert set(workflow["issue_families"][0]["source_refs"]) <= source_ids

    assert jurisdiction["decision"]["jurisdiction"] == "California"
    assert jurisdiction["decision"]["first_issue_family"] == "voluntary leaving"
    assert len(jurisdiction["candidates"]) == 3
    selected = [
        candidate
        for candidate in jurisdiction["candidates"]
        if candidate["disposition"] == "SELECTED_FOR_SOURCE_DEVELOPMENT"
    ]
    assert len(selected) == 1
    assert selected[0]["jurisdiction"] == "California"
    assert family_plan["jurisdiction"] == "California"
    assert family_plan["first_narrow_branch"]["guide_section"] == "VQ 365"
    assert family_plan["execution_authorized"] is False
    assert len(family_plan["coverage_blocks"]) == 5
    assert len(family_plan["required_variants_per_base_family"]) == 5
    protocol_variants = set(protocol["matter_family"]["planned_variant_types"])
    family_variants = {
        variant["variant_type"]
        for variant in family_plan["required_variants_per_base_family"]
    }
    assert protocol_variants == family_variants
    assert protocol_variants == set(data_plan["required_versions_per_family"])
    assert len(family_plan["first_family_archetypes"]) == 4
    assert "complete base families" in family_plan["partition_rule"]
    assert decision_sources["execution_authorized"] is False
    assert "NO_PROTECTED_CASES_OR_OUTCOMES" in decision_sources["status"]
    precedents = decision_sources["california_precedent_packet"]["decisions"]
    assert len(precedents) == 6
    assert len({decision["source_id"] for decision in precedents}) == 6
    assert all(len(decision["sha256"]) == 64 for decision in precedents)
    precedent_ids = {decision["source_id"] for decision in precedents}
    for archetype in family_plan["first_family_archetypes"]:
        assert set(archetype["precedent_refs"]) <= precedent_ids
    assert len(decision_sources["released_decision_corpora"]) == 5
    assert all(
        "Do not" in source["not_permitted"]
        for source in decision_sources["released_decision_corpora"]
    )

    assert sources["matter_sources"] == []
    assert "MATTER_SOURCES_NOT_YET_QUALIFIED" in sources["status"]
    assert len(sources["sources"]) >= 20
    for source in sources["sources"]:
        assert source["name"]
        assert source["authors"]
        assert source["uri"].startswith("https://")
        assert source["version"]
        assert source["role"]

    assert (
        qualification["status"]
        == "WORKFLOW_AND_DEVELOPMENT_SOURCES_QUALIFIED__NO_PROTECTED_MATTER_SOURCE_QUALIFIED"
    )
    assert qualification["execution_authorized"] is False
    audits = {audit["source_name"]: audit for audit in qualification["audits"]}
    spec = audits["RegLab SPEC benchmark"]
    assert len(spec["revision"]) == 40
    assert len(spec["artifact_sha256"]) == 64
    assert spec["observed_rows"] == sum(spec["observed_answer_counts"].values())
    assert "DO_NOT_COPY_OR_REDISTRIBUTE" in spec["disposition"]
    assert "No LICENSE" in spec["license_finding"]
    judgmentbench = audits["JudgmentBench"]
    assert judgmentbench["observed_components"]["tasks"] == 30
    assert judgmentbench["observed_components"]["human_comparative_judgments"] == 1530
    assert "PROTECTED_SET_INELIGIBLE" in judgmentbench["disposition"]
    cocobench = audits["CoCoBench public sample"]
    assert cocobench["observed_components"]["tasks"] == 5
    assert cocobench["observed_components"]["supporting_documents"] == 15
    assert "PROTECTED_SET_INELIGIBLE" in cocobench["disposition"]
    process = audits["US Department of Labor UI benefits-administration process map"]
    quality = audits["US Department of Labor ET Handbook No. 301"]
    current = audits["US Department of Labor UI claimant journey"]
    california = audits["California voluntary-leaving public authority base"]
    cross_jurisdiction = audits[
        "Cross-jurisdiction public unemployment decision collections"
    ]
    assert process["artifact_sha256"] == workflow["source_refs"][0]["sha256"]
    assert quality["artifact_sha256"] == workflow["source_refs"][1]["sha256"]
    assert current["artifact_sha256"] == workflow["source_refs"][2]["sha256"]
    assert process["observed_components"]["adjudication_steps"] == 6
    assert quality["observed_components"]["issue_guide_sheets"] == 15
    assert current["observed_components"]["fact_finding_stage_present"] is True
    assert "NOT_MATTER_DATA" in process["disposition"]
    assert "NOT_MATTER_DATA" in quality["disposition"]
    assert "NOT_MATTER_DATA" in current["disposition"]
    assert "NOT_MATTER_DATA" in california["disposition"]
    assert "PRACTITIONER_CONFIRMATION_REQUIRED" in california["disposition"]
    assert len(california["precedent_packet"]["decision_ids"]) == 6
    assert "STRUCTURE_DISCOVERY_ONLY" in cross_jurisdiction["disposition"]
    assert "Massachusetts" in cross_jurisdiction["privacy_finding"]
    assert (ROOT / data_plan["data_access_paths"]["public_source_development"]["artifact"]).is_file()
    assert (ROOT / data_plan["data_access_paths"]["authorized_historical_records"]["artifact"]).is_file()

    assert matter_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert matter_schema["additionalProperties"] is False
    assert matter_schema["properties"]["schema_version"]["const"] == 2
    assert "workflow_node_ids" in matter_schema["required"]
    assert "failure_mode_ids" in matter_schema["required"]
    variants = matter_schema["$defs"]["variant"]["properties"]["variant_type"]["enum"]
    assert "conflicting_party_accounts" in variants
    source_required = matter_schema["$defs"]["source_record"]["required"]
    assert source_required == ["uri", "revision", "license", "sha256", "role"]

    assert workflow_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert workflow_schema["additionalProperties"] is False
    node_required = workflow_schema["$defs"]["node"]["required"]
    for field in ["inputs", "decision_or_action", "outputs", "failure_modes", "source_refs"]:
        assert field in node_required


if __name__ == "__main__":
    validate()
    print("minimum sufficient legal benchmark protocol: valid")
