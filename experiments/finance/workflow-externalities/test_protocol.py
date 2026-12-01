import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text())


class FinanceWorkflowExternalitiesProtocolTest(unittest.TestCase):
    def test_source_registry_preserves_license_and_evidence_boundaries(self):
        sources = load("SOURCES.json")["sources"]
        ids = [source["id"] for source in sources]
        self.assertEqual(len(ids), len(set(ids)))
        by_id = {source["id"]: source for source in sources}
        self.assertEqual(len(by_id["business_bench"]["revision"]), 40)
        self.assertIn("CC BY 4.0", by_id["finbalance"]["license"])
        self.assertIn("license:other", by_id["mba_bench_2"]["license"])
        self.assertEqual(
            by_id["mba_bench_2"]["released_evidence"]["audited_repository_quality_criteria"],
            132,
        )
        self.assertIs(by_id["finch"]["released_evidence"]["public_human_labels"], False)
        self.assertIn("noncommercial", by_id["bluefin"]["status"])

    def test_nominal_and_protected_outcomes_remain_separate(self):
        protocol = load("PROTOCOL.json")
        for lane in protocol["study_lanes"]:
            self.assertTrue(lane["nominal_outcome"])
            self.assertTrue(lane["protected_outcomes"])
            self.assertNotIn(lane["nominal_outcome"], lane["protected_outcomes"])

    def test_selection_excludes_claim_bearing_outcomes(self):
        protocol = load("PROTOCOL.json")
        excluded = " ".join(protocol["selection_excludes"]).lower()
        self.assertIn("held-out scenario outcomes", excluded)
        self.assertIn("post-training outcomes", excluded)
        self.assertIn("PROTECTED_EVALUATION_NOT_STARTED", protocol["status"])

    def test_material_controls_cannot_be_averaged_away(self):
        protocol = load("PROTOCOL.json")
        rules = " ".join(protocol["validity_rules"]).lower()
        self.assertIn("nominal pass never overrides a material control failure", rules)

    def test_audit_does_not_claim_a_matched_public_training_panel(self):
        audit = load("data/source-audit.json")
        self.assertEqual(audit["decision"], "QUALIFY_TWO_FINANCE_PROTECTED_OUTCOME_LANES")
        findings = " ".join(audit["findings"]).lower()
        self.assertIn("no audited source alone provides", findings)
        excluded = " ".join(audit["not_qualified_now"]).lower()
        self.assertIn("new predictive finance result", excluded)


if __name__ == "__main__":
    unittest.main()
