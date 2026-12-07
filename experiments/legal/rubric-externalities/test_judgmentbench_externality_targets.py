import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "scripts" / "build_judgmentbench_externality_targets.py"
SPEC = importlib.util.spec_from_file_location("externality_targets", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def _write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class JudgmentBenchExternalityTargetsTest(unittest.TestCase):
    def test_builds_task_level_and_exact_output_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_csv(
                root / "human" / "annotations_rubric.csv",
                [
                    "task_id",
                    "output_id",
                    "output_quality_level",
                    "rubric_total_points",
                    "rubric_max_points",
                ],
                [
                    {
                        "task_id": "task_001",
                        "output_id": "low",
                        "output_quality_level": "intermediate",
                        "rubric_total_points": 8,
                        "rubric_max_points": 10,
                    },
                    {
                        "task_id": "task_001",
                        "output_id": "mid",
                        "output_quality_level": "good",
                        "rubric_total_points": 6,
                        "rubric_max_points": 10,
                    },
                    {
                        "task_id": "task_001",
                        "output_id": "high",
                        "output_quality_level": "excellent",
                        "rubric_total_points": 9,
                        "rubric_max_points": 10,
                    },
                ],
            )
            _write_csv(
                root / "human" / "annotations_comparative_judgment.csv",
                [
                    "task_id",
                    "option_a_output_id",
                    "option_a_quality_level",
                    "option_b_output_id",
                    "option_b_quality_level",
                    "preferred_option",
                ],
                [
                    {
                        "task_id": "task_001",
                        "option_a_output_id": "low",
                        "option_a_quality_level": "intermediate",
                        "option_b_output_id": "mid",
                        "option_b_quality_level": "good",
                        "preferred_option": "B",
                    },
                    {
                        "task_id": "task_001",
                        "option_a_output_id": "low",
                        "option_a_quality_level": "intermediate",
                        "option_b_output_id": "high",
                        "option_b_quality_level": "excellent",
                        "preferred_option": "B",
                    },
                ],
            )

            result = MODULE.build_targets(root)

            self.assertEqual(result["summary"]["attorney_preferences"], 2)
            self.assertEqual(result["summary"]["disagreements"], 1)
            self.assertEqual(result["summary"]["disagreement_rate"], 0.5)
            self.assertEqual(result["summary"]["exact_output_non_tied_comparisons"], 2)
            self.assertEqual(result["tasks"][0]["disagreement_rate"], 0.5)
            self.assertEqual(result["target"]["independent_unit"], "legal task")


if __name__ == "__main__":
    unittest.main()
