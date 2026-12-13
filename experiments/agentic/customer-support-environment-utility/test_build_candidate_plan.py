import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "scripts" / "build_candidate_plan.py"
SPEC = importlib.util.spec_from_file_location("build_candidate_plan", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def synthetic_measurement() -> dict:
    records = []
    for index in range(16):
        successes = index % 5
        mass = 2.0 * successes * (5 - successes) / 4.0
        output_tokens = 500 + 100 * index
        records.append(
            {
                "task_id": f"task-{index:02d}",
                "task_type": f"family-{index % 4}",
                "scored_attempts": 5,
                "successes": successes,
                "success_rate": successes / 5,
                "mixed_outcomes": 0 < successes < 5,
                "completion_advantage_mass": mass,
                "completion_signal_density_per_million_output_tokens": (
                    1_000_000.0 * mass / output_tokens
                ),
                "output_tokens": output_tokens,
                "tool_calls": 10,
                "cost_usd": 0.1,
            }
        )
    return {
        "measurement_id": "state_bench_customer_support_starting_agent_v1",
        "source_revision": "a" * 40,
        "domain": "customer_support",
        "split": "train",
        "requested_runs_per_task": 5,
        "expected_attempts": 80,
        "summary": {
            "starting_agent": {"model_name": "test-model", "reasoning_level": "high"},
            "task_count": 16,
            "scored_attempts": 80,
            "invalid_attempts": {},
            "per_task": records,
        },
    }


def synthetic_protocol() -> dict:
    return {
        "study_id": "customer_support_environment_utility_v1",
        "source": {"revision": "a" * 40, "training_trajectory_count": 16},
    }


def synthetic_source_traces() -> dict:
    records = []
    for index in range(16):
        tool = f"tool-{index % 6}"
        records.append(
            {
                "task_id": f"task-{index:02d}",
                "message_count": 4 + index % 3,
                "assistant_message_count": 2,
                "user_message_count": 2 + index % 2,
                "assistant_content_chars": 100 + index,
                "user_content_chars": 50 + index,
                "tool_call_count": 2 + index % 4,
                "unique_tool_count": 1 + index % 2,
                "tool_transition_count": 1 + index % 3,
                "unique_tool_transition_count": 1 + index % 2,
                "confirmed_mutation_count": index % 2,
                "preview_call_count": (index + 1) % 2,
                "failed_tool_call_count": 0,
                "tools": {tool: 1},
                "behavior_tokens": {f"tool:{tool}": 1, f"pattern:{index % 4}": 1},
            }
        )
    return {
        "measurement_id": "state_bench_customer_support_source_traces_v1",
        "source_revision": "a" * 40,
        "domain": "customer_support",
        "split": "train",
        "held_out_task_definitions_read": False,
        "held_out_outcomes_opened": False,
        "per_task": records,
    }


class CandidatePlanTest(unittest.TestCase):
    def test_candidates_are_matched_and_deterministic(self):
        first = MODULE.build_plan(synthetic_measurement(), synthetic_protocol(), 8, 9)
        second = MODULE.build_plan(synthetic_measurement(), synthetic_protocol(), 8, 9)
        self.assertEqual(first, second)
        self.assertEqual(first["predicted_choice"], "policy_relative")
        self.assertFalse(first["held_out_outcomes_opened"])
        self.assertEqual(
            set(first["candidates"]),
            {
                "source_proportional",
                "deterministic_random",
                "static_difficulty",
                "policy_relative",
            },
        )
        for candidate in first["candidates"].values():
            self.assertEqual(candidate["count"], 8)
            self.assertEqual(len(candidate["task_ids"]), 8)
            self.assertEqual(len(candidate["membership_sha256"]), 64)

    def test_incomplete_measurement_is_rejected(self):
        measurement = synthetic_measurement()
        measurement["summary"]["invalid_attempts"] = {"missing_file": 1}
        with self.assertRaisesRegex(ValueError, "infrastructure-invalid"):
            MODULE.build_plan(measurement, synthetic_protocol(), 8, 9)

    def test_trace_enriched_candidate_adds_behavior_coverage(self):
        result = MODULE.build_plan(
            synthetic_measurement(),
            synthetic_protocol(),
            8,
            9,
            synthetic_source_traces(),
        )
        self.assertEqual(result["predicted_choice"], "trace_enriched")
        self.assertIn("trace_enriched", result["candidates"])
        self.assertEqual(len(result["candidates"]), 5)
        for candidate in result["candidates"].values():
            coverage = candidate["source_trace_behavior_coverage"]
            self.assertGreaterEqual(coverage["mean_pairwise_cosine_distance"], 0)
            self.assertTrue(coverage["unique_tools"])

    def test_trace_measurement_cannot_open_held_out_data(self):
        traces = synthetic_source_traces()
        traces["held_out_outcomes_opened"] = True
        with self.assertRaisesRegex(ValueError, "held-out outcomes"):
            MODULE.build_plan(synthetic_measurement(), synthetic_protocol(), 8, 9, traces)


if __name__ == "__main__":
    unittest.main()
