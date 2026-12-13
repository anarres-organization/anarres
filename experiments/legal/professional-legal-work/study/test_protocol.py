"""Integrity tests for the minimum sufficient legal benchmark design."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "validate_protocol", ROOT / "scripts" / "validate_protocol.py"
)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class MinimumSufficientLegalBenchmarkTest(unittest.TestCase):
    def setUp(self) -> None:
        self.protocol = json.loads((ROOT / "PROTOCOL.json").read_text())
        self.workflow = json.loads((ROOT / "WORKFLOW_MAP.json").read_text())
        self.sources = json.loads((ROOT / "SOURCES.json").read_text())
        self.qualification = json.loads((ROOT / "SOURCE_QUALIFICATION.json").read_text())
        self.jurisdiction = json.loads((ROOT / "JURISDICTION_SELECTION.json").read_text())
        self.family_plan = json.loads((ROOT / "CASE_FAMILY_PLAN.json").read_text())
        self.data_plan = json.loads((ROOT / "DATA_PLAN.json").read_text())
        self.decision_sources = json.loads(
            (ROOT / "DECISION_SOURCE_MAP.json").read_text()
        )
        self.schema = json.loads((ROOT / "matter-family.schema.json").read_text())

    def test_protocol_validator(self) -> None:
        VALIDATOR.validate()

    def test_no_execution_or_outcomes_are_present(self) -> None:
        self.assertFalse(self.protocol["execution_authorized"])
        self.assertFalse(self.protocol["protected_outcomes_present"])
        self.assertIn("NO_OUTCOMES_COLLECTED", self.protocol["status"])

    def test_one_candidate_workflow_is_selected_but_not_claimed_as_complete(self) -> None:
        scope = self.protocol["candidate_scope"]
        self.assertIn("unemployment-insurance", scope["workflow"])
        self.assertEqual(scope["first_issue_family"], "voluntary leaving")
        self.assertIn("PRACTITIONER", scope["qualification_status"])
        self.assertEqual(self.workflow["status"], "SOURCE_GROUNDED_DRAFT")
        self.assertFalse(self.workflow["review"]["completed"])

    def test_california_is_selected_for_sources_but_not_claimed_as_validated(self) -> None:
        self.assertEqual(self.jurisdiction["decision"]["jurisdiction"], "California")
        self.assertIn("PRACTITIONER_CONFIRMATION_REQUIRED", self.jurisdiction["status"])
        self.assertIn("current practice", " ".join(self.jurisdiction["decision"]["still_required"]))

    def test_case_family_plan_is_design_only_and_covers_the_workflow(self) -> None:
        self.assertFalse(self.family_plan["execution_authorized"])
        self.assertIn("NO_EVALUATION_CASES_OR_OUTCOMES", self.family_plan["status"])
        block_ids = {block["block_id"] for block in self.family_plan["coverage_blocks"]}
        self.assertEqual(
            block_ids,
            {
                "separation_classification",
                "reason_and_causation",
                "preservation_of_employment",
                "record_sufficiency",
                "determination_record",
            },
        )
        variants = {
            variant["variant_type"]
            for variant in self.family_plan["required_variants_per_base_family"]
        }
        self.assertIn("missing_decisive_fact", variants)
        self.assertIn("irrelevant_material_control", variants)

    def test_variant_scope_is_consistent_across_public_artifacts(self) -> None:
        protocol_variants = set(self.protocol["matter_family"]["planned_variant_types"])
        family_variants = {
            variant["variant_type"]
            for variant in self.family_plan["required_variants_per_base_family"]
        }
        self.assertEqual(protocol_variants, family_variants)
        self.assertEqual(
            protocol_variants, set(self.data_plan["required_versions_per_family"])
        )

    def test_first_narrow_branch_has_separable_decision_elements(self) -> None:
        branch = self.family_plan["first_narrow_branch"]
        self.assertEqual(branch["guide_section"], "VQ 365")
        self.assertEqual(len(branch["decision_elements"]), 4)
        archetypes = {
            archetype["archetype_id"]
            for archetype in self.family_plan["first_family_archetypes"]
        }
        self.assertIn("definite_offer_and_start_date", archetypes)
        self.assertIn("changed_offer_before_departure", archetypes)

    def test_released_decisions_anchor_development_without_entering_protected_set(self) -> None:
        self.assertFalse(self.decision_sources["execution_authorized"])
        decisions = self.decision_sources["california_precedent_packet"]["decisions"]
        self.assertEqual(len(decisions), 6)
        decision_ids = {decision["decision_id"] for decision in decisions}
        self.assertEqual(
            decision_ids,
            {"P-B-277", "P-B-366", "P-B-123", "P-R-380", "P-R-136", "P-R-278"},
        )
        rules = " ".join(self.decision_sources["use_rules"])
        self.assertIn("may not be copied into a protected case", rules)
        self.assertIn("may not supply California labels", rules)

    def test_each_first_family_is_tied_to_pinned_precedent(self) -> None:
        source_ids = {
            decision["source_id"]
            for decision in self.decision_sources["california_precedent_packet"][
                "decisions"
            ]
        }
        for archetype in self.family_plan["first_family_archetypes"]:
            self.assertTrue(archetype["precedent_refs"])
            self.assertLessEqual(set(archetype["precedent_refs"]), source_ids)

    def test_other_state_decisions_are_discovery_sources_only(self) -> None:
        corpora = self.decision_sources["released_decision_corpora"]
        self.assertEqual({source["jurisdiction"] for source in corpora}, {
            "Massachusetts", "New Jersey", "Michigan", "New York", "Maryland"
        })
        for source in corpora:
            self.assertIn("Do not", source["not_permitted"])
        screening = self.decision_sources["cross_jurisdiction_screening"]
        self.assertEqual(len(screening["examples"]), 3)
        self.assertIn("did not add a new top-level California element", screening["conclusion"])

    def test_public_and_authorized_data_paths_are_explicitly_separated(self) -> None:
        paths = self.data_plan["data_access_paths"]
        public = paths["public_source_development"]
        historical = paths["authorized_historical_records"]
        self.assertIn("protected claim", public["cannot_support"].lower())
        self.assertIn("AUTHORIZATION", historical["status"])
        self.assertIn("do not enter", historical["public_repository_rule"])
        public_text = (ROOT / public["artifact"]).read_text()
        historical_text = (ROOT / historical["artifact"]).read_text()
        self.assertIn("cannot serve as the untouched test", public_text)
        self.assertIn("No restricted record enters the public repository", historical_text)

    def test_review_guide_precedes_case_finalization(self) -> None:
        review = self.protocol["practitioner_review"]
        self.assertEqual(review["artifact"], "REVIEW_GUIDE.md")
        self.assertIn("before any evaluation case", review["timing"])
        guide = (ROOT / review["artifact"]).read_text()
        self.assertIn("Which mistakes in this workflow are most consequential?", guide)
        self.assertIn("## Decision boundary checklist", guide)
        self.assertIn("### 4. Changed circumstances before departure", guide)
        self.assertIn("These decisions do not\nsupply California outcomes", guide)
        self.assertIn("approved for case construction", guide)
        self.assertIn("Only after these items are complete", guide)

    def test_pilot_has_concrete_but_noninferential_construction_targets(self) -> None:
        target = self.data_plan["initial_construction_target"]
        self.assertEqual(target["development_base_families"], 8)
        self.assertEqual(target["development_matters"], 40)
        self.assertEqual(target["protected_base_families_minimum"], 4)
        self.assertEqual(target["protected_matters_minimum"], 20)
        self.assertIn("do not establish sample sufficiency", target["interpretation"])

    def test_public_sources_and_protected_cases_are_separate_data_layers(self) -> None:
        layers = {layer["layer"]: layer for layer in self.data_plan["data_layers"]}
        self.assertFalse(layers["published_precedent_packet"]["protected_eligible"])
        self.assertFalse(layers["california_authority_packet"]["protected_eligible"])
        self.assertTrue(layers["original_protected_families"]["protected_eligible"])
        self.assertIn("No version", self.data_plan["partition_rule"])

    def test_pilot_comparison_and_review_are_scoped(self) -> None:
        self.assertEqual(
            self.data_plan["system_design"]["minimum_fixed_system_configurations"], 4
        )
        self.assertEqual(
            self.data_plan["system_design"]["planned_development_outputs"], 480
        )
        self.assertIn("two-by-two", self.data_plan["system_design"]["comparison"])
        self.assertIn(
            "overlapping assignments", self.data_plan["review_design"]["assignment_rule"]
        )
        self.assertIn(
            "pairwise system conclusion", self.data_plan["primary_protected_decision"]
        )
        self.assertFalse(self.data_plan["execution_authorized"])

    def test_map_covers_the_full_initial_decision_sequence(self) -> None:
        node_ids = [node["node_id"] for node in self.workflow["nodes"]]
        self.assertEqual(
            node_ids,
            [
                "issue_assignment",
                "fact_finding",
                "sufficiency_check",
                "apply_law_and_policy",
                "document_determination",
            ],
        )
        failures = " ".join(
            failure for node in self.workflow["nodes"] for failure in node["failure_modes"]
        )
        self.assertIn("premature determination", failures)
        self.assertIn("wrong or outdated rule", failures)

    def test_reduction_cannot_drop_required_legal_coverage(self) -> None:
        reduction = self.protocol["benchmark_reduction"]
        self.assertIn("workflow decisions", " ".join(reduction["coverage_requirements"]))
        self.assertIn("high-severity", reduction["forbidden_shortcut"])
        self.assertIn("uniform random panels", " ".join(reduction["comparison_baselines"]))
        self.assertIn("item-response", " ".join(reduction["comparison_baselines"]))

    def test_matter_family_is_the_primary_unit_and_is_never_split(self) -> None:
        self.assertEqual(
            self.protocol["matter_family"]["primary_unit"],
            "base legal matter family",
        )
        self.assertIn("same base matter family", self.protocol["partitions"]["forbidden_split"])
        self.assertIn("untouched matter families", self.protocol["analysis_rules"][2])

    def test_outcome_families_remain_separate(self) -> None:
        outcomes = self.protocol["outcomes"]
        self.assertIsNone(outcomes["composite_score"])
        self.assertIn("missing_information_recognized", outcomes["information_sufficiency"])
        self.assertIn("appropriate_next_action", outcomes["next_action"])
        self.assertIn("blinded_pairwise_preference", outcomes["professional_use"])

    def test_protected_outcomes_remain_unseen(self) -> None:
        rule = self.protocol["partitions"]["inspection_rule"].lower()
        self.assertIn("remain unread", rule)
        self.assertIn("frozen", rule)

    def test_public_method_sources_are_not_matter_data(self) -> None:
        self.assertEqual(self.sources["matter_sources"], [])
        audits = {audit["source_name"]: audit for audit in self.qualification["audits"]}
        for name in [
            "US Department of Labor UI benefits-administration process map",
            "US Department of Labor ET Handbook No. 301",
            "US Department of Labor UI claimant journey",
        ]:
            self.assertIn("NOT_MATTER_DATA", audits[name]["disposition"])

    def test_unlicensed_source_is_not_copied(self) -> None:
        audit = self.qualification["audits"][0]
        self.assertIn("DO_NOT_COPY_OR_REDISTRIBUTE", audit["disposition"])
        self.assertEqual(audit["observed_rows"], 250)
        self.assertFalse(self.qualification["execution_authorized"])

    def test_schema_records_workflow_and_failure_coverage(self) -> None:
        self.assertEqual(self.schema["properties"]["schema_version"]["const"], 2)
        self.assertIn("workflow_node_ids", self.schema["required"])
        self.assertIn("failure_mode_ids", self.schema["required"])
        variants = self.schema["$defs"]["variant"]["properties"]["variant_type"]["enum"]
        self.assertIn("conflicting_party_accounts", variants)

    def test_release_manifest(self) -> None:
        repository = ROOT.parents[3]
        for line in (ROOT / "MANIFEST.sha256").read_text().splitlines():
            expected, relative = line.split("  ", 1)
            actual = hashlib.sha256((repository / relative).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, relative)


if __name__ == "__main__":
    unittest.main()
