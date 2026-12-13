import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "collect_quality", ROOT / "collect_physical_quality_metrics.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_collects_a_hash_bound_proxy_matrix(tmp_path):
    evaluation = {
        "artifact": "anarres_mlip_candidate_efs_evaluation_v1",
        "dataset_sha256": "data",
        "model_sha256": "model",
        "records": {"validation": 20},
        "metrics": {
            "loss": 1.2,
            "energy_mae_per_atom": 0.1,
            "force_mae": 0.2,
            "stress_mae_per_atom": 0.3,
        },
    }
    evaluation_path = tmp_path / "evaluation.json"
    evaluation_path.write_text(json.dumps(evaluation), encoding="utf-8")
    manifest = {
        "evaluations": [
            {
                "candidate_id": "candidate",
                "seed": 1,
                "pass": 2,
                "path": "evaluation.json",
                "sha256": MODULE.sha256(evaluation_path),
            }
        ]
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    result = MODULE.collect(manifest_path)
    assert result["records"][0]["heldout_loss"] == 1.2
    assert result["records"][0]["model_sha256"] == "model"


def test_rejects_duplicate_evaluation_entries(tmp_path):
    manifest = {
        "evaluations": [
            {"candidate_id": "candidate", "seed": 1, "pass": 0, "path": "a"},
            {"candidate_id": "candidate", "seed": 1, "pass": 0, "path": "b"},
        ]
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    try:
        MODULE.collect(path)
    except FileNotFoundError as error:
        raise AssertionError("duplicate entries should be rejected before file access") from error
    except ValueError as error:
        assert "duplicate evaluation entry" in str(error)
    else:
        raise AssertionError("duplicate entries were accepted")
