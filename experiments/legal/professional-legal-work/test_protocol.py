"""Integrity tests for the professional legal work study design."""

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


class ProfessionalLegalWorkProtocolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.protocol = json.loads((ROOT / "PROTOCOL.json").read_text())
        self.sources = json.loads((ROOT / "SOURCES.json").read_text())
        self.qualification = json.loads((ROOT / "SOURCE_QUALIFICATION.json").read_text())
        self.schema = json.loads((ROOT / "matter-family.schema.json").read_text())

    def test_protocol_validator(self) -> None:
        VALIDATOR.validate()

    def test_no_execution_or_outcomes_are_present(self) -> None:
        self.assertFalse(self.protocol["execution_authorized"])
        self.assertFalse(self.protocol["protected_outcomes_present"])
        self.assertIn("NO_OUTCOMES_COLLECTED", self.protocol["status"])

    def test_matter_family_is_the_primary_unit(self) -> None:
        self.assertEqual(self.protocol["matter_family"]["primary_unit"], "base legal matter")
        self.assertIn("matter family", self.protocol["analysis_rules"][0])
        self.assertIn("near-duplicate", self.protocol["partitions"]["forbidden_split"])

    def test_professional_outcomes_remain_separate(self) -> None:
        outcomes = self.protocol["outcomes"]
        self.assertIsNone(outcomes["composite_score"])
        self.assertIn("blinded_pairwise_preference", outcomes["professional_use"])
        self.assertIn("estimated_revision_effort", outcomes["professional_use"])
        self.assertIn("source_support_for_claim", outcomes["direct_checks"])

    def test_no_canonical_trace_is_required(self) -> None:
        self.assertFalse(self.protocol["review"]["canonical_trace_required"])
        self.assertIn(
            "acceptable actions", " ".join(self.protocol["matter_family"]["required_legal_review"])
        )

    def test_protected_outcomes_remain_unseen(self) -> None:
        rule = self.protocol["partitions"]["inspection_rule"].lower()
        self.assertIn("remain unread", rule)
        self.assertIn("frozen", rule)

    def test_training_requires_a_qualified_measurement(self) -> None:
        training = self.protocol["stages"][-1]
        self.assertEqual(training["name"], "training-environment decision")
        self.assertIn("qualified measurement", training["unlock_condition"])

    def test_sources_have_roles_and_no_matter_source_is_claimed(self) -> None:
        self.assertEqual(self.sources["matter_sources"], [])
        roles = " ".join(source["role"] for source in self.sources["sources"]).lower()
        self.assertIn("ongoing", roles)
        self.assertIn("pairwise", roles)
        self.assertIn("missing-information", roles)

    def test_schema_requires_immutable_source_identity(self) -> None:
        required = self.schema["$defs"]["source_record"]["required"]
        self.assertIn("revision", required)
        self.assertIn("license", required)
        self.assertIn("sha256", required)

    def test_unlicensed_source_is_not_treated_as_qualified(self) -> None:
        audit = self.qualification["audits"][0]
        self.assertIn("DO_NOT_COPY_OR_REDISTRIBUTE", audit["disposition"])
        self.assertEqual(audit["observed_rows"], 250)
        self.assertEqual(audit["observed_rows"], sum(audit["observed_answer_counts"].values()))
        self.assertFalse(self.qualification["execution_authorized"])

    def test_public_development_sources_cannot_become_the_protected_test(self) -> None:
        development_audits = self.qualification["audits"][1:]
        self.assertEqual({audit["source_name"] for audit in development_audits}, {
            "JudgmentBench",
            "CoCoBench public sample",
        })
        for audit in development_audits:
            self.assertIn("PROTECTED_SET_INELIGIBLE", audit["disposition"])
            self.assertTrue(audit["permitted_uses"])

    def test_release_manifest(self) -> None:
        repository = ROOT.parents[2]
        for line in (ROOT / "MANIFEST.sha256").read_text().splitlines():
            expected, relative = line.split("  ", 1)
            actual = hashlib.sha256((repository / relative).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, relative)


if __name__ == "__main__":
    unittest.main()
