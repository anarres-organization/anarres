"""Tests for the frozen prospective study boundary and completeness gate."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

STUDY_ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_PATH = STUDY_ROOT / "PROSPECTIVE_STUDY_PROTOCOL.json"

SPEC = importlib.util.spec_from_file_location(
    "check_prospective_completeness",
    STUDY_ROOT / "scripts" / "check_prospective_completeness.py",
)
assert SPEC and SPEC.loader
GATE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = GATE
SPEC.loader.exec_module(GATE)


class ProspectiveCompletenessGateTests(unittest.TestCase):
    def _full_valid_receipts(self) -> list[dict]:
        import json

        proto = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
        digest = GATE.protocol_sha256(PROTOCOL_PATH)
        budget = proto["run_matrix"]["matched_compute_budget"]["generated_action_tokens_per_run"]
        receipts = []
        for cand in proto["run_matrix"]["candidates"]:
            for beta in proto["run_matrix"]["kl_betas"]:
                for seed in proto["run_matrix"]["paired_seeds"]:
                    receipts.append(
                        {
                            "candidate": cand,
                            "kl_beta": beta,
                            "seed": seed,
                            "protocol_sha256": digest,
                            "status": "complete",
                            "heldout_accessed": False,
                            "infrastructure_failure_rate": 0.01,
                            "generated_action_tokens": budget,
                        }
                    )
        return receipts

    def test_protocol_freezes_complete_boundary(self) -> None:
        import json

        proto = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
        self.assertEqual(proto["status"], "frozen_pending_execution")
        self.assertFalse(proto["heldout_accessed"])
        self.assertEqual(proto["run_matrix"]["total_required_runs"], 24)
        self.assertEqual(len(GATE.expected_run_keys(proto)), 24)
        self.assertIn("abstain_no_train_rule", proto["predicted_candidate_ranking"])
        self.assertIn("completeness_gate", proto)

    def test_complete_24_receipts_unlock_heldout(self) -> None:
        report = GATE.evaluate_completeness(PROTOCOL_PATH, self._full_valid_receipts())
        self.assertTrue(report["heldout_unlocked"])
        self.assertEqual(report["errors"], [])

    def test_missing_receipt_keeps_heldout_sealed(self) -> None:
        receipts = self._full_valid_receipts()[:-1]
        report = GATE.evaluate_completeness(PROTOCOL_PATH, receipts)
        self.assertFalse(report["heldout_unlocked"])
        self.assertEqual(len(report["missing_runs"]), 1)

    def test_infra_failure_and_hash_mismatch_keep_heldout_sealed(self) -> None:
        receipts = self._full_valid_receipts()
        receipts[0]["infrastructure_failure_rate"] = 0.25
        receipts[1]["protocol_sha256"] = "0" * 64
        receipts[2]["heldout_accessed"] = True
        report = GATE.evaluate_completeness(PROTOCOL_PATH, receipts)
        self.assertFalse(report["heldout_unlocked"])
        self.assertGreaterEqual(len(report["errors"]), 3)


if __name__ == "__main__":
    unittest.main()
