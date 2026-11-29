import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "build_mochi_starting_policy_probe_plan", ROOT / "build_mochi_starting_policy_probe_plan.py"
)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class MochiStartingPolicyProbePlanTest(unittest.TestCase):
    def test_checked_in_artifact_is_current(self) -> None:
        expected = json.dumps(MODULE.build(), indent=2, sort_keys=True) + "\n"
        self.assertEqual(MODULE.OUTPUT.read_text(encoding="utf-8"), expected)

    def test_plan_uses_the_actual_campaign_initializer(self) -> None:
        plan = MODULE.build()
        self.assertEqual(plan["starting_policy"]["id"], "mochi_v5_sft_step_2100")
        self.assertIsNone(plan["starting_policy"]["matched_micro210_score"])

    def test_probe_bank_covers_development_sources_once(self) -> None:
        plan = MODULE.build()
        bank = plan["probe_bank"]
        source_count = plan["development_panel"]["source_count"]
        self.assertEqual(source_count, 26)
        self.assertEqual(
            bank["planned_attempts"],
            source_count * bank["prompt_groups_per_source"] * bank["attempts_per_prompt_group"],
        )
        self.assertTrue(bank["no_optimizer_updates"])

    def test_target_selection_waits_for_source_qualification(self) -> None:
        selection = MODULE.build()["target_selection"]
        self.assertIsNone(selection["selected_candidate"])
        self.assertEqual(selection["candidate_count"], 93)
        self.assertEqual(selection["metadata_only_ranking_top_10"][0]["candidate_id"], "v3-mix-005")
        self.assertEqual(selection["metadata_only_ranking_top_10"][0]["new_sources"], [])


if __name__ == "__main__":
    unittest.main()
