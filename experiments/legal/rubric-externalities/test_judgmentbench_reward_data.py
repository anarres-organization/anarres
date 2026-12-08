import ast
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class JudgmentBenchRewardDataTest(unittest.TestCase):
    def test_protocol_preserves_task_boundaries_and_omits_holdout_labels(self):
        protocol = json.loads((ROOT / "JUDGMENTBENCH_REWARD_MODEL_PROTOCOL.json").read_text())
        split = protocol["task_split"]
        groups = [set(split[f"{name}_tasks"]) for name in ("fit", "qualification", "holdout")]
        self.assertEqual([len(group) for group in groups], [12, 6, 12])
        self.assertEqual(len(set().union(*groups)), 30)
        self.assertFalse(groups[0] & groups[1])
        self.assertFalse(groups[0] & groups[2])
        self.assertFalse(groups[1] & groups[2])
        self.assertFalse(protocol["inputs"]["rubric_visible"])
        self.assertEqual(
            protocol["model"]["objective"],
            "pairwise Bradley-Terry loss over one scalar score per candidate output",
        )
        self.assertEqual(protocol["model"]["seeds"], [42, 77])

    def test_training_entry_point_parses_without_optional_gpu_dependencies(self):
        source = (ROOT / "scripts" / "train_judgmentbench_reward_model.py").read_text()
        ast.parse(source)
        self.assertIn('run["training_metrics"]', source)
        self.assertIn('run["qualification_metrics"]', source)

    def test_builder_uses_only_labeled_development_exports(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            tasks = tmp / "tasks.csv"
            outputs = tmp / "outputs.csv"
            annotations = tmp / "annotations.csv"
            tasks.write_text(
                "task_id,prompt\n"
                'task_fit,"fit prompt"\n'
                'task_qualification,"qualification prompt"\n'
                'task_holdout,"holdout prompt"\n'
            )
            outputs.write_text(
                "output_id,output_text\n"
                'out_1,"one"\n'
                'out_2,"two"\n'
                'out_3,"three"\n'
                'out_4,"four"\n'
                'out_5,"five"\n'
                'out_6,"six"\n'
            )
            annotations.write_text(
                "annotation_id,task_id,option_a_output_id,option_b_output_id,preferred_output_id\n"
                "ann_fit,task_fit,out_1,out_2,out_2\n"
                "ann_qualification,task_qualification,out_3,out_4,out_3\n"
                "ann_holdout,task_holdout,out_5,out_6,out_6\n"
            )
            panel_dir = tmp / "data"
            panel_dir.mkdir()
            (panel_dir / "judgmentbench-qualification-panel.json").write_text(
                json.dumps({"annotations": [{"annotation_id": "ann_holdout", "split": "holdout"}]})
            )
            context = tmp / "context.json"
            context.write_text(
                json.dumps(
                    {
                        "tasks": {
                            task: {"retrieved_text": f"context for {task}"}
                            for task in ("task_fit", "task_qualification", "task_holdout")
                        }
                    }
                )
            )
            protocol = tmp / "protocol.json"
            protocol.write_text(
                json.dumps(
                    {
                        "status": "FROZEN_PENDING_EXECUTION",
                        "source": {
                            "sha256": {
                                "tasks.csv": _sha(tasks),
                                "outputs.csv": _sha(outputs),
                                "annotations_comparative_judgment.csv": _sha(annotations),
                            }
                        },
                        "task_split": {
                            "fit_tasks": ["task_fit"],
                            "qualification_tasks": ["task_qualification"],
                            "holdout_tasks": ["task_holdout"],
                        },
                    }
                )
            )
            subprocess.run(
                [
                    "python3",
                    str(ROOT / "scripts" / "build_judgmentbench_reward_data.py"),
                    "--protocol",
                    str(protocol),
                    "--tasks",
                    str(tasks),
                    "--outputs",
                    str(outputs),
                    "--annotations",
                    str(annotations),
                    "--context",
                    str(context),
                    "--output-dir",
                    str(tmp / "built"),
                ],
                check=True,
            )
            fit = _jsonl(tmp / "built" / "fit.jsonl")
            qualification = _jsonl(tmp / "built" / "qualification.jsonl")
            holdout = _jsonl(tmp / "built" / "holdout-inputs.jsonl")
            self.assertEqual(fit[0]["chosen_output_id"], "out_2")
            self.assertEqual(qualification[0]["chosen_output_id"], "out_3")
            self.assertNotIn("chosen", holdout[0])
            self.assertNotIn("preferred_output_id", holdout[0])
            self.assertTrue(holdout[0]["frozen_direct_comparison_panel"])


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


if __name__ == "__main__":
    unittest.main()
