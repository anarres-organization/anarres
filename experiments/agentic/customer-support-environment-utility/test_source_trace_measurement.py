import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "scripts" / "measure_source_trajectories.py"
SPEC = importlib.util.spec_from_file_location("measure_source_trajectories", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SourceTraceMeasurementTest(unittest.TestCase):
    def test_behavior_measurement_preserves_ordered_tool_evidence(self):
        conversation = [
            {"role": "system", "content": "help"},
            {"role": "user", "content": "return this"},
            {
                "role": "assistant",
                "content": "I will check.",
                "tool_calls": [
                    {"name": "lookup", "arguments": {"id": "x"}, "result": {"status": "ok"}},
                    {
                        "name": "change",
                        "arguments": {"confirm": False},
                        "result": {"status": "preview"},
                    },
                ],
            },
            {"role": "user", "content": "yes"},
            {
                "role": "assistant",
                "content": "done",
                "tool_calls": [
                    {
                        "name": "change",
                        "arguments": {"confirm": True},
                        "result": {"status": "complete"},
                    }
                ],
            },
            {"role": "user", "content": "[TASK_DONE]"},
        ]
        result = MODULE.measure_conversation(conversation)
        self.assertEqual(result["tool_call_count"], 3)
        self.assertEqual(result["unique_tool_count"], 2)
        self.assertEqual(result["preview_call_count"], 1)
        self.assertEqual(result["confirmed_mutation_count"], 1)
        self.assertEqual(result["behavior_tokens"]["transition:lookup>change"], 1)
        self.assertEqual(result["behavior_tokens"]["transition:change>change"], 1)
        self.assertNotIn("[TASK_DONE]", result)

    def test_malformed_tool_calls_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "tool_calls"):
            MODULE.measure_conversation([{"role": "assistant", "tool_calls": {}}])


if __name__ == "__main__":
    unittest.main()
