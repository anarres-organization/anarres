import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


PACKET_BUILDER = _load(
    "semantic_packets",
    ROOT / "scripts" / "build_judgmentbench_semantic_packets.py",
)
MAPPER = _load(
    "semantic_mapper",
    ROOT / "scripts" / "run_judgmentbench_semantic_mapper.py",
)


def _write_csv(path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class JudgmentBenchSemanticMappingTest(unittest.TestCase):
    def test_packets_exclude_outcomes_and_keep_all_rubric_items(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tasks = root / "tasks.csv"
            items = root / "rubric_items.csv"
            _write_csv(
                tasks,
                ["task_id", "task_category", "task_type", "task", "prompt"],
                [
                    {
                        "task_id": "task_001",
                        "task_category": "Litigation",
                        "task_type": "Analysis",
                        "task": "Advise the client.",
                        "prompt": "Identify the governing law and recommend the next step.",
                    }
                ],
            )
            _write_csv(
                items,
                [
                    "rubric_item_id",
                    "task_id",
                    "item_order",
                    "section",
                    "label",
                    "weight",
                    "scoring_mode",
                    "max_score",
                ],
                [
                    {
                        "rubric_item_id": "item_1",
                        "task_id": "task_001",
                        "item_order": "1",
                        "section": "Substance",
                        "label": "Recommends a supported next step",
                        "weight": "2",
                        "scoring_mode": "binary",
                        "max_score": "2",
                    }
                ],
            )
            result = PACKET_BUILDER.build_packets(tasks, items)
            packet = result["packets"][0]
            self.assertEqual(result["summary"], {"tasks": 1, "rubric_items": 1})
            self.assertEqual(packet["rubric_items"][0]["rubric_item_id"], "item_1")
            serialized = json.dumps(packet).lower()
            self.assertNotIn("preferred_option", serialized)
            self.assertNotIn("quality_level", serialized)

    def test_mapper_validation_rejects_missing_items(self):
        schema = json.loads((ROOT / "JUDGMENTBENCH_SEMANTIC_SCHEMA.json").read_text())
        packet = {"task_id": "task_001", "rubric_items": [{"rubric_item_id": "item_1"}]}
        result = {
            "task_id": "task_001",
            "task_demand": {
                "axis_levels": {axis: 0 for axis in schema["task_axes"]},
                "axis_evidence": {},
                "judgment_types": ["none"],
                "deliverable_count": 1,
                "source_dependence": "low",
                "evidence": ["Advise the client"],
                "confidence": "high",
            },
            "rubric_items": [],
        }
        with self.assertRaisesRegex(ValueError, "item IDs"):
            MAPPER._validate(result, packet, schema)

    def test_audit_sample_is_deterministic(self):
        packets = [{"task_id": f"task_{index:03d}"} for index in range(30)]
        first = MAPPER._select_task_ids(packets, 0.2)
        second = MAPPER._select_task_ids(packets, 0.2)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 6)

    def test_released_mapping_resolution_is_qualified(self):
        audit = json.loads(
            (ROOT / "data" / "judgmentbench-semantic-mapping-audit.json").read_text()
        )
        self.assertEqual(audit["status"], "SEMANTIC_MAPPING_AUDITED")
        self.assertEqual(audit["models"]["primary"], "gpt-6-luna")
        adjudication = audit["comparisons"]["primary_vs_adjudicator"]
        self.assertEqual(adjudication["tasks"], 6)
        self.assertGreaterEqual(adjudication["broad_axis_agreement"], 0.9)
        self.assertLess(
            adjudication["fine_axis_agreement"],
            adjudication["broad_axis_agreement"],
        )

    def test_target_is_repeatable_but_model_abstains(self):
        reliability = json.loads(
            (ROOT / "data" / "judgmentbench-externality-target-reliability.json").read_text()
        )
        model = json.loads(
            (ROOT / "data" / "judgmentbench-externality-model-development.json").read_text()
        )
        self.assertEqual(reliability["tasks"], 30)
        self.assertGreater(reliability["pearson_split_half"]["median"], 0.6)
        self.assertEqual(model["independent_unit"], "legal task")
        self.assertEqual(model["freeze_decision"], "ABSTAIN_NO_SCORE_FREEZE")
        self.assertGreater(
            model["metrics"]["semantic_plus_starting_proxy"]["brier"],
            model["metrics"]["task_mean"]["brier"],
        )

    def test_optional_comments_remain_mechanism_evidence(self):
        audit = json.loads(
            (ROOT / "data" / "judgmentbench-comment-mechanism-audit.json").read_text()
        )
        self.assertEqual(audit["summary"]["eligible_commented_comparisons"], 138)
        self.assertEqual(audit["summary"]["factor_counts"]["presentation"]["comments"], 42)
        self.assertIn("selection-biased", audit["claim_boundary"])
        self.assertIn("not improve", " ".join(audit["interpretation"]))


if __name__ == "__main__":
    unittest.main()
