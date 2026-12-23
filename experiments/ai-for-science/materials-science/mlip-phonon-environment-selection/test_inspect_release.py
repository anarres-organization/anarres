import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("inspect_release", ROOT / "inspect_release.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_release_report_preserves_prospective_failure_and_evidence_boundary():
    report = MODULE.build_report()
    assert report["development"]["curve_rmse_thz"] < 0.08
    assert report["prospective"]["best_environment_decisions"] == 0
    assert report["prospective"]["target_regression_roc_auc"] < 0.5
    assert report["boundary"]["selected_environment_outside_support"] is True
    assert report["boundary"]["no_training_best_at_all_budgets"] is True
    assert report["boundary"]["physical_quality_audit_status"].endswith(
        "retrospective_mechanism_audit"
    )
