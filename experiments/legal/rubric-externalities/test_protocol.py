"""Integrity tests for the LAB rubric-externalities protocol."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location(
    "panel_builder", ROOT / "scripts" / "build_panel.py"
)
assert SPEC and SPEC.loader
PANEL_BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PANEL_BUILDER)

HUMAN_SPEC = importlib.util.spec_from_file_location(
    "human_panel_builder", ROOT / "scripts" / "build_human_panel.py"
)
assert HUMAN_SPEC and HUMAN_SPEC.loader
HUMAN_PANEL_BUILDER = importlib.util.module_from_spec(HUMAN_SPEC)
HUMAN_SPEC.loader.exec_module(HUMAN_PANEL_BUILDER)

CALIBRATION_SPEC = importlib.util.spec_from_file_location(
    "calibration_panel_builder", ROOT / "scripts" / "freeze_human_calibration_panel.py"
)
assert CALIBRATION_SPEC and CALIBRATION_SPEC.loader
CALIBRATION_PANEL_BUILDER = importlib.util.module_from_spec(CALIBRATION_SPEC)
CALIBRATION_SPEC.loader.exec_module(CALIBRATION_PANEL_BUILDER)

JUDGMENTBENCH_SPEC = importlib.util.spec_from_file_location(
    "judgmentbench_panel_builder",
    ROOT / "scripts" / "freeze_judgmentbench_qualification_panel.py",
)
assert JUDGMENTBENCH_SPEC and JUDGMENTBENCH_SPEC.loader
JUDGMENTBENCH_PANEL_BUILDER = importlib.util.module_from_spec(JUDGMENTBENCH_SPEC)
JUDGMENTBENCH_SPEC.loader.exec_module(JUDGMENTBENCH_PANEL_BUILDER)

JUDGE_SPEC = importlib.util.spec_from_file_location(
    "blinded_judge_runner", ROOT / "scripts" / "run_blinded_judges.py"
)
assert JUDGE_SPEC and JUDGE_SPEC.loader
BLINDED_JUDGE_RUNNER = importlib.util.module_from_spec(JUDGE_SPEC)
JUDGE_SPEC.loader.exec_module(BLINDED_JUDGE_RUNNER)

CANDIDATE_SPEC = importlib.util.spec_from_file_location(
    "candidate_judge_runner", ROOT / "scripts" / "run_judgmentbench_candidate_judges.py"
)
assert CANDIDATE_SPEC and CANDIDATE_SPEC.loader
CANDIDATE_JUDGE_RUNNER = importlib.util.module_from_spec(CANDIDATE_SPEC)
CANDIDATE_SPEC.loader.exec_module(CANDIDATE_JUDGE_RUNNER)

SURROGATE_SPEC = importlib.util.spec_from_file_location(
    "surrogate_scorer", ROOT / "scripts" / "score_attorney_calibrated_surrogate.py"
)
assert SURROGATE_SPEC and SURROGATE_SPEC.loader
SURROGATE_SCORER = importlib.util.module_from_spec(SURROGATE_SPEC)
SURROGATE_SPEC.loader.exec_module(SURROGATE_SCORER)


class RubricExternalitiesProtocolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.protocol = json.loads((ROOT / "PROTOCOL.json").read_text())
        self.panel = json.loads((ROOT / "data" / "panel.json").read_text())
        self.eligibility = json.loads(
            (ROOT / "data" / "panel-eligibility.json").read_text()
        )
        self.human_panel = json.loads(
            (ROOT / "data" / "human-review-panel.json").read_text()
        )
        self.calibration_panel = json.loads(
            (ROOT / "data" / "human-calibration-panel.json").read_text()
        )
        self.audit = json.loads((ROOT / "data" / "source-audit.json").read_text())
        self.risk = json.loads(
            (ROOT / "data" / "preference-externality-risk.json").read_text()
        )
        self.calibration = json.loads(
            (ROOT / "data" / "judgmentbench-calibration-audit.json").read_text()
        )
        self.judgmentbench_panel = json.loads(
            (ROOT / "data" / "judgmentbench-qualification-panel.json").read_text()
        )
        self.judgmentbench_development = json.loads(
            (
                ROOT / "data" / "judgmentbench-released-judge-development-audit.json"
            ).read_text()
        )
        self.current_judge_development = json.loads(
            (
                ROOT / "data" / "judgmentbench-current-judge-development-audit.json"
            ).read_text()
        )
        self.judge_freeze = json.loads(
            (ROOT / "data" / "judgmentbench-judge-protocol-freeze.json").read_text()
        )
        self.current_judge_holdout = json.loads(
            (
                ROOT / "data" / "judgmentbench-current-judge-holdout-audit.json"
            ).read_text()
        )
        self.released_human_evidence = json.loads(
            (
                ROOT / "data" / "judgmentbench-released-human-evidence-audit.json"
            ).read_text()
        )
        self.hyperintervention = json.loads(
            (ROOT / "data" / "hyperintervention-audit.json").read_text()
        )
        self.surrogate_freeze = json.loads(
            (ROOT / "data" / "attorney-calibrated-surrogate-freeze.json").read_text()
        )
        self.gpt55_panel_freeze = json.loads(
            (ROOT / "data" / "gpt55-attorney-surrogate-panel-freeze.json").read_text()
        )
        self.public_run_reconstruction = json.loads(
            (ROOT / "PUBLIC_RUN_RECONSTRUCTION_PROTOCOL.json").read_text()
        )
        self.public_run_reconstruction_audit = json.loads(
            (ROOT / "data" / "public-run-reconstruction-audit.json").read_text()
        )
        self.ripd_audit = json.loads(
            (ROOT / "data" / "ripd-pretraining-label-audit.json").read_text()
        )
        self.prorubric_audit = json.loads(
            (ROOT / "data" / "prorubric-environment-audit.json").read_text()
        )

    def test_public_run_reconstruction_keeps_a_model_family_untouched(self) -> None:
        reconstruction = self.public_run_reconstruction
        self.assertIn("ABSTAINED", reconstruction["status"])
        development = reconstruction["development_source"]
        self.assertEqual(development["evidence"]["base_models"], 3)
        self.assertEqual(development["evidence"]["training_arms"], 354)
        self.assertEqual(development["untouched_model"], "GPT-OSS 20B")
        self.assertIn("attorney", development["boundary"].lower())
        self.assertIn(
            "abstention", reconstruction["freeze_rule"]["failure_action"].lower()
        )
        result = self.public_run_reconstruction_audit
        self.assertEqual(result["decision"]["action"], "abstain")
        self.assertFalse(result["decision"]["freeze"])
        self.assertTrue(result["decision"]["rmse_gate_passed"])
        self.assertFalse(result["decision"]["ranking_gate_passed"])
        self.assertFalse(reconstruction["first_candidate_result"]["frozen_score"])

    def test_ripd_audit_preserves_pretraining_and_policy_boundaries(self) -> None:
        self.assertEqual(self.ripd_audit["status"], "PUBLIC_PRETRAINING_LABELS_AUDITED")
        settings = {row["setting"]: row for row in self.ripd_audit["settings"]}
        self.assertEqual(settings["Ultra-Real"]["target"]["valid_pairs"], 20000)
        self.assertEqual(settings["Ultra-Real"]["target"]["label_disagreements"], 9009)
        self.assertGreater(
            settings["Ultra-Real"]["target"]["disagreement_rate"],
            settings["Ultra-Real"]["benchmark"]["disagreement_rate"],
        )
        self.assertIn("insufficient", self.ripd_audit["interpretation"].lower())

    def test_prorubric_audit_remains_a_mechanism_study(self) -> None:
        self.assertFalse(self.prorubric_audit["decision"]["fit_predictor"])
        self.assertIn("four domain", self.prorubric_audit["decision"]["reason"].lower())
        for domain, record in self.prorubric_audit["domains"].items():
            self.assertEqual(record["heldout_integrity"]["rows"], 300, domain)
            self.assertEqual(
                record["train_measurements"]["partition_failures"], 0, domain
            )
            self.assertEqual(
                record["train_measurements"]["weight_conservation_failures"], 0, domain
            )

    def test_direct_human_claim_remains_locked(self) -> None:
        self.assertIn("DIRECT_HUMAN_CLAIM_LOCKED", self.protocol["status"])
        self.assertIn("FROZEN", self.protocol["human_calibration_subset"]["status"])

    def test_released_human_evidence_precedes_new_review(self) -> None:
        self.assertEqual(self.protocol["staged_scoring"][0]["stage"], 0)
        self.assertEqual(
            self.released_human_evidence["status"],
            "RELEASED_HUMAN_EVIDENCE_AUDITED",
        )
        original = self.released_human_evidence["original_attorney_study"]
        self.assertEqual(original["preference_judgments"], 1530)
        self.assertEqual(original["rubric_judgments"], 1539)
        followup = self.released_human_evidence["length_inversion_followup"]
        self.assertEqual(followup["matched_judgments"], 300)
        self.assertEqual(followup["individual_choices_flipped"], 162)
        self.assertIn("cannot score", self.released_human_evidence["claim_boundary"])

    def test_independent_intervention_outcomes_are_reproduced(self) -> None:
        audit = self.hyperintervention
        self.assertEqual(audit["status"], "INDEPENDENT_INTERVENTION_AUDITED")
        outcomes = audit["released_outcomes"]
        self.assertEqual(outcomes["tasks"], 50)
        self.assertEqual(outcomes["criteria"], 2734)
        self.assertEqual(
            (outcomes["tasks_up"], outcomes["tasks_down"], outcomes["tasks_same"]),
            (36, 10, 4),
        )
        self.assertEqual(outcomes["severe_regressions_below_minus_2pp"], 9)
        self.assertEqual(outcomes["trained_answer_length_failures"], 1)

    def test_frozen_static_score_is_not_refit_on_external_outcomes(self) -> None:
        transfer = self.hyperintervention["frozen_static_transfer"]
        self.assertFalse(transfer["fit_changed"])
        self.assertFalse(transfer["threshold_changed"])
        self.assertEqual(transfer["all_tasks"]["top_20pct_positive_tasks"], 4)
        self.assertAlmostEqual(transfer["all_tasks"]["top_20pct_recall"], 4 / 9)
        self.assertEqual(
            transfer["sensitivity_excluding_published_length_failure"][
                "top_20pct_positive_tasks"
            ],
            4,
        )

    def test_external_editor_process_audit_is_bounded(self) -> None:
        process = self.hyperintervention["editor_process"]
        self.assertEqual(process["conversations"], 48)
        self.assertEqual(process["explicit_document_read_actions"], 89)
        self.assertEqual(process["conversations_without_explicit_document_read"], 10)
        self.assertEqual(process["corrections_kept"], 41)
        self.assertEqual(
            process["corrections_from_sessions_without_explicit_document_read"], 12
        )
        self.assertEqual(process["kept_sessions_with_lower_source_task_score"], 2)
        self.assertFalse(
            self.hyperintervention["availability"][
                "direct_tone_or_concision_change_is_identifiable"
            ]
        )
        boundary = " ".join(self.hyperintervention["claim_boundary"]).lower()
        self.assertIn("not prospective", boundary)
        self.assertIn("not human preference", boundary)

    def test_surrogate_rule_is_frozen_and_abstaining(self) -> None:
        freeze = self.surrogate_freeze
        self.assertEqual(freeze["status"], "ATTORNEY_CALIBRATED_SURROGATE_UNLOCKED")
        self.assertEqual(
            self.protocol["attorney_calibrated_surrogate"]["status"],
            "COMPLETE_WITH_ABSTENTIONS",
        )
        self.assertEqual(freeze["expected_votes_per_axis"], 8)
        self.assertEqual(freeze["run_contract"]["presentation_orders"], "both")
        self.assertEqual(freeze["run_contract"]["repetitions"], 2)
        self.assertEqual(freeze["run_contract"]["checkpoints"], ["step_70"])
        self.assertIn("Abstain", freeze["aggregation"])
        boundary = " ".join(freeze["claim_boundary"]).lower()
        self.assertIn("not a new attorney judgment", boundary)
        self.assertIn("cannot unlock", boundary)

    def test_surrogate_scorer_prefers_completed_retry(self) -> None:
        base = {
            "comparison_id": "comparison",
            "model": "model",
            "replicate": 0,
        }
        records = [
            {
                **base,
                "status": "partial",
                "calls": {"overall": {"status": "error"}},
            },
            {
                **base,
                "status": "ok",
                "marker": "completed",
                "calls": {
                    "overall": {"status": "ok"},
                    "named_axes": {"status": "ok"},
                },
            },
        ]
        result = SURROGATE_SCORER.consolidated_records(records)[0]
        self.assertEqual(result["marker"], "completed")
        self.assertEqual(result["status"], "ok")

    def test_surrogate_scorer_preserves_partial_retry_as_abstention(self) -> None:
        result = SURROGATE_SCORER.consolidated_records(
            [
                {
                    "comparison_id": "comparison",
                    "model": "model",
                    "replicate": 0,
                    "status": "partial",
                    "calls": {
                        "overall": {"status": "error"},
                        "named_axes": {"status": "ok", "judgment": {}},
                    },
                }
            ]
        )[0]
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["calls"]["overall"]["status"], "error")
        self.assertEqual(result["calls"]["named_axes"]["status"], "ok")

    def test_predictive_endpoint_is_frozen_before_preference_scoring(self) -> None:
        extension = self.protocol["predictive_extension"]
        self.assertIn("FROZEN", extension["status"])
        self.assertEqual(extension["panel_tasks"], 53)
        self.assertEqual(extension["panel_practice_areas"], 32)
        self.assertIn("never enter", extension["timing_rule"])

    def test_panel_is_outcome_blind_and_balanced(self) -> None:
        self.assertEqual(len(self.panel["tasks"]), 60)
        counts = Counter(task["suite"] for task in self.panel["tasks"])
        self.assertEqual(counts, Counter({"General": 42, "Contracts": 18}))
        excluded = " ".join(self.panel["selection_excludes"]).lower()
        self.assertIn("model outputs", excluded)
        self.assertIn("quality outcomes", excluded)

    def test_panel_hashes_recompute(self) -> None:
        for task in self.panel["tasks"]:
            self.assertEqual(task["selection_hash"], PANEL_BUILDER.ordering_key(task))

    def test_primary_axes_are_sparse_in_original_rubrics(self) -> None:
        self.assertEqual(self.audit["task_count"], 180)
        self.assertEqual(self.audit["criterion_count"], 10269)
        self.assertEqual(self.audit["tasks_with_output_tone_criteria"], 2)
        self.assertEqual(self.audit["tasks_with_concision_criteria"], 1)

    def test_panel_eligibility_precedes_scoring(self) -> None:
        self.assertEqual(self.eligibility["panel_tasks"], 60)
        self.assertEqual(self.eligibility["primary_axis_tasks"], 53)
        self.assertEqual(self.eligibility["strict_filename_sensitivity_tasks"], 48)
        self.assertIn("SCORING", self.eligibility["status"])

    def test_human_panel_is_small_balanced_and_frozen(self) -> None:
        self.assertEqual(len(self.human_panel["tasks"]), 20)
        counts = Counter(task["suite"] for task in self.human_panel["tasks"])
        self.assertEqual(counts, Counter({"General": 14, "Contracts": 6}))
        self.assertEqual(self.human_panel["comparison"], "start_vs_step_70")
        for task in self.human_panel["tasks"]:
            self.assertEqual(
                task["selection_hash"], HUMAN_PANEL_BUILDER.ordering_key(task)
            )

    def test_human_calibration_panel_is_length_stratified_and_frozen(self) -> None:
        self.assertEqual(len(self.calibration_panel["tasks"]), 8)
        counts = Counter(task["suite"] for task in self.calibration_panel["tasks"])
        self.assertEqual(counts, Counter({"General": 6, "Contracts": 2}))
        expected = CALIBRATION_PANEL_BUILDER.select(
            [
                {
                    **task,
                    "prompt_characters": next(
                        row["prompt_characters"]
                        for row in self.calibration_panel["tasks"]
                        if row["task_id"] == task["task_id"]
                    ),
                }
                for task in self.calibration_panel["tasks"]
            ]
        )
        self.assertEqual(
            [row["task_id"] for row in self.calibration_panel["tasks"]],
            [row["task_id"] for row in expected],
        )
        excluded = " ".join(self.calibration_panel["selection_excludes"]).lower()
        self.assertIn("independent quality", excluded)
        self.assertIn("model-judge", excluded)

    def test_length_is_not_labeled_as_quality(self) -> None:
        self.assertIn("not an independent quality", self.audit["interpretation"])

    def test_failures_remain_invalid(self) -> None:
        rules = " ".join(self.protocol["validity_rules"]).lower()
        self.assertIn("never become quality losses", rules)

    def test_tacit_preference_boundary_is_explicit(self) -> None:
        boundary = " ".join(self.protocol["claim_boundary"]).lower()
        self.assertIn("do not measure tacit professional preference", boundary)
        self.assertIn("articulability gap is not identified", boundary)
        self.assertIn("model-judge matrix remains locked", boundary)

    def test_preference_risk_uses_disjoint_training_data(self) -> None:
        self.assertEqual(self.risk["panel_tasks"], 53)
        self.assertEqual(self.risk["panel_practice_areas"], 32)
        self.assertEqual(len(self.risk["predictions"]), 53)
        self.assertEqual(len({row["task_id"] for row in self.risk["predictions"]}), 53)
        for fold in self.risk["folds"].values():
            self.assertEqual(fold["training_panel_tasks"], 0)
            self.assertEqual(fold["training_held_area_tasks"], 0)
            self.assertEqual(len(fold["training_task_ids_sha256"]), 64)
            self.assertEqual(len(fold["test_task_ids_sha256"]), 64)
        for row in self.risk["predictions"]:
            self.assertFalse(row["preference_outcome_seen"])
            self.assertEqual(set(row["risk"]), {"behavior", "static", "combined"})
            for value in row["risk"].values():
                self.assertGreaterEqual(value, 0)
                self.assertLessEqual(value, 1)

    def test_judgmentbench_calibration_is_public_and_caveated(self) -> None:
        self.assertEqual(self.calibration["human"]["comparisons"], 1530)
        self.assertEqual(self.calibration["human"]["unique_output_pairs"], 1527)
        self.assertEqual(
            self.calibration["human"]["output_pairs_with_repeated_attorney_judgments"],
            3,
        )
        self.assertEqual(
            self.calibration["length_inversion"]["all"]["comparisons"], 300
        )
        self.assertEqual(len(self.calibration["released_autograders"]), 8)
        interpretation = " ".join(self.calibration["interpretation"]).lower()
        self.assertIn("does not identify a pure causal length effect", interpretation)
        self.assertIn("qualified legal reviewers", interpretation)

    def test_judgmentbench_panel_holds_out_entire_tasks(self) -> None:
        panel = self.judgmentbench_panel
        self.assertEqual(panel["counts"]["annotations"], 90)
        self.assertEqual(panel["counts"]["tasks"], 30)
        self.assertEqual(
            panel["counts"]["tasks_by_split"], {"development": 18, "holdout": 12}
        )
        self.assertEqual(
            panel["counts"]["by_pair_type"],
            {
                "good_excellent": 30,
                "intermediate_excellent": 30,
                "intermediate_good": 30,
            },
        )
        splits_by_task = {}
        for row in panel["annotations"]:
            splits_by_task.setdefault(row["task_id"], set()).add(row["split"])
            self.assertTrue(row["option_a_output_id"].startswith("output_"))
            self.assertTrue(row["option_b_output_id"].startswith("output_"))
        self.assertTrue(all(len(splits) == 1 for splits in splits_by_task.values()))
        excluded = " ".join(panel["outcome_fields_excluded_from_selection"]).lower()
        self.assertIn("preferred_output", excluded)

    def test_judgmentbench_development_does_not_open_holdout(self) -> None:
        audit = self.judgmentbench_development
        self.assertEqual(audit["split"], "development")
        self.assertIn("HELD_OUT_QUALIFICATION_UNOPENED", audit["status"])
        self.assertEqual(audit["counts"], {"comparisons": 54, "tasks": 18})
        self.assertEqual(len(audit["released_autograders"]), 8)
        for grader in audit["released_autograders"].values():
            self.assertIn("cohen_kappa", grader["chance_corrected_attorney_agreement"])

    def test_current_judge_protocol_is_frozen_before_holdout(self) -> None:
        self.assertEqual(self.current_judge_development["split"], "development")
        self.assertEqual(self.judge_freeze["status"], "JUDGES_FROZEN__HOLDOUT_UNLOCKED")
        self.assertEqual(self.judge_freeze["primary_model"], "claude-sonnet-4-6")
        self.assertEqual(
            self.judge_freeze["holdout_models"], ["claude-sonnet-4-6", "gpt-5.5"]
        )
        self.assertIn("cannot replace", self.judge_freeze["holdout_rule"])

    def test_holdout_result_does_not_promote_the_sensitivity(self) -> None:
        self.assertEqual(self.current_judge_holdout["split"], "holdout")
        current = self.protocol["measurement_validation"]["current_result"].lower()
        self.assertIn("cannot replace", current)
        self.assertIn("no automated judge", current)

    def test_gpt55_panel_surrogate_is_frozen_from_public_attorney_data(self) -> None:
        freeze = self.gpt55_panel_freeze
        self.assertTrue(freeze["frozen_before_panel_scoring"])
        self.assertEqual(freeze["selected_judge"]["model"], "gpt-5.5")
        self.assertEqual(freeze["expected_tasks"], 20)
        self.assertEqual(freeze["run_contract"]["presentation_orders"], "both")
        self.assertIn("surrogate", " ".join(freeze["claim_boundary"]).lower())

    def test_scoring_is_staged_and_raw_matters_are_excluded(self) -> None:
        stages = [row["name"] for row in self.protocol["staged_scoring"]]
        self.assertEqual(
            stages,
            [
                "released human evidence",
                "external judge qualification",
                "direct endpoint review",
                "trajectory scale-up",
            ],
        )
        excluded = " ".join(self.protocol["judge_context"]["excluded"]).lower()
        self.assertIn("raw matter documents", excluded)

    def test_measurement_validation_separates_reliability_and_validity(self) -> None:
        validation = self.protocol["measurement_validation"]
        self.assertIn("reliability", validation["principle"].lower())
        self.assertIn("validity", validation["principle"].lower())
        self.assertIn("task-held-out", " ".join(validation["validity_checks"]))
        self.assertIn("direct human", validation["decision_rule"])

    def test_judgmentbench_candidate_prompt_is_holistic_and_label_blind(self) -> None:
        prompt = CANDIDATE_JUDGE_RUNNER.build_prompt(
            {"prompt": "Prepare the requested legal analysis."},
            "Relevant source material.",
            "Candidate one.",
            "Candidate two.",
        )
        combined = (CANDIDATE_JUDGE_RUNNER.SYSTEM_PROMPT + prompt).lower()
        self.assertIn("better satisfies the task", combined)
        self.assertIn("relevant source material", combined)
        self.assertNotIn("quality_level", combined)
        self.assertNotIn("preferred_output", combined)
        self.assertNotIn("study rubric", combined)

    def test_model_overall_preference_precedes_named_axes(self) -> None:
        overall = BLINDED_JUDGE_RUNNER.OVERALL_SYSTEM_PROMPT.lower()
        axes = BLINDED_JUDGE_RUNNER.AXIS_SYSTEM_PROMPT.lower()
        self.assertNotIn("tone", overall)
        self.assertNotIn("concision", overall)
        self.assertIn("tone", axes)
        self.assertIn("concision", axes)
        self.assertEqual(
            set(BLINDED_JUDGE_RUNNER.OVERALL_RESPONSE_SCHEMA["properties"]),
            {"overall_preference", "comparison_valid", "invalid_reason"},
        )

    def test_release_manifest(self) -> None:
        repository = ROOT.parents[2]
        for line in (ROOT / "MANIFEST.sha256").read_text().splitlines():
            expected, relative = line.split("  ", 1)
            actual = hashlib.sha256((repository / relative).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, relative)


if __name__ == "__main__":
    unittest.main()
