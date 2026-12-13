import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).parent / "score_physical_quality_audit.py"
SPEC = importlib.util.spec_from_file_location("quality_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def outcome(candidate, seed, training_pass, utility):
    return {
        "candidate_id": candidate,
        "seed": seed,
        "pass": training_pass,
        "model_sha256": f"{candidate}-{seed}-{training_pass}",
        "utility_thz": utility,
    }


def test_scores_proxy_physical_externalities_and_decisions():
    development = {
        "seed_level_curves": [
            outcome("a", 1, 1, -0.2),
            outcome("a", 2, 1, -0.1),
            outcome("b", 1, 1, 0.1),
            outcome("b", 2, 1, 0.2),
        ]
    }
    prospective = {"seed_level_curves": []}
    proxy_records = []
    certificate_records = []
    for candidate in ("a", "b"):
        for seed in (1, 2):
            proxy_records.append(
                {
                    "candidate_id": candidate,
                    "seed": seed,
                    "pass": 0,
                    "model_sha256": "starting",
                    "heldout_loss": 1.0,
                }
            )
            certificate_records.append(
                {
                    "candidate_id": candidate,
                    "seed": seed,
                    "pass": 0,
                    "model_sha256": "starting",
                    "overall_certificate": 1.0,
                }
            )
            proxy_records.append(
                {
                    "candidate_id": candidate,
                    "seed": seed,
                    "pass": 1,
                    "model_sha256": f"{candidate}-{seed}-1",
                    "heldout_loss": 0.5 if candidate == "a" else 0.8,
                }
            )
            certificate_records.append(
                {
                    "candidate_id": candidate,
                    "seed": seed,
                    "pass": 1,
                    "model_sha256": f"{candidate}-{seed}-1",
                    "overall_certificate": 0.4 if candidate == "a" else 1.1,
                }
            )

    result = MODULE.score(
        development,
        prospective,
        {"records": proxy_records},
        {"records": certificate_records},
    )
    assert result["summary"]["rows"] == 4
    assert result["summary"]["proxy_physical_externalities"] == 2
    assert result["summary"]["externality_rate_among_proxy_improvements"] == 0.5
    assert result["decisions"][0]["proxy_selected_candidate"] == "a"
    assert result["decisions"][0]["physical_best_candidate"] == "b"
    assert abs(result["summary"]["mean_proxy_selection_regret_thz"] - 0.3) < 1e-12
    assert result["summary"]["certificate_physical_spearman"] > 0.89


def test_rejects_incomplete_proxy_matrix():
    development = {"seed_level_curves": [outcome("a", 1, 1, 0.1)]}
    try:
        MODULE.score(development, {"seed_level_curves": []}, {"records": []})
    except ValueError as error:
        assert "incomplete proxy matrix" in str(error)
    else:
        raise AssertionError("incomplete matrix was accepted")
