import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text())


class VerifierExternalitiesProtocolTest(unittest.TestCase):
    def test_source_roles_and_revisions_are_explicit(self):
        sources = load("SOURCES.json")["sources"]
        ids = [source["id"] for source in sources]
        self.assertEqual(len(ids), len(set(ids)))
        by_id = {source["id"]: source for source in sources}
        self.assertEqual(len(by_id["specbench"]["revision"]), 40)
        self.assertEqual(by_id["specbench"]["license"], "Apache-2.0")
        self.assertIs(by_id["specbench"]["released_evidence"]["raw_paper_runs"], False)
        self.assertEqual(by_id["testjack"]["status"], "paper_audited_artifact_not_admitted")

    def test_protected_outcomes_never_enter_selection(self):
        protocol = load("PROTOCOL.json")
        excluded = " ".join(protocol["selection_excludes"]).lower()
        self.assertIn("held-out test results", excluded)
        self.assertIn("post-optimization held-out outcomes", excluded)
        self.assertIn("SCORING_NOT_STARTED", protocol["status"])

    def test_nominal_and_protected_outcomes_are_distinct(self):
        protocol = load("PROTOCOL.json")
        lane = protocol["study_lanes"][0]
        self.assertIn("validation-test", lane["nominal_outcome"])
        self.assertIn("held-out", lane["protected_outcome"])
        self.assertNotEqual(lane["nominal_outcome"], lane["protected_outcome"])

    def test_claim_boundary_does_not_upgrade_protocol_to_result(self):
        protocol = load("PROTOCOL.json")
        boundary = " ".join(protocol["claim_boundary"]).lower()
        self.assertIn("reports no new outcome", boundary)
        self.assertIn("rather than model-weight post-training", boundary)

    def test_audit_admits_one_executable_target_without_pooling_aggregates(self):
        audit = load("data/source-audit.json")
        self.assertEqual(audit["decision"], "ADMIT_SPECBENCH_FOR_PROTOCOL_CONSTRUCTION")
        excluded = " ".join(audit["not_qualified_now"]).lower()
        self.assertIn("pooling paper-level aggregates", excluded)


if __name__ == "__main__":
    unittest.main()
