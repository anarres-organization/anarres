import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).parent / "scripts" / "ingest_haenseroth_dressler_2026_certification.py"
SPEC = importlib.util.spec_from_file_location("certification_ingest", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def certificate(overall, label, family):
    return {
        "metadata": {"label": label, "family": family},
        "aggregate": {
            "overall": overall,
            "gates_passed": 10,
            "gates_total": 10,
            "sub_scores": {"smoothness": overall},
            "n_total_calls": 100,
        },
    }


def write_errors(path, force, energy):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"Mean absolute force error: {force} eV/Angstrom\n"
        f"Mean relative force error: {force * 2}\n"
        f"Mean absolute energy error per atom: {energy} eV/atom\n",
        encoding="utf-8",
    )


def test_reconstructs_proxy_quality_mismatch(tmp_path):
    settings = {
        "starting": ("mace_mp_small", 0.25, 0.90, "foundation"),
        "naive": ("naive", 0.05, 0.04, "finetuned"),
        "lora": ("lora", 0.06, 0.88, "finetuned"),
        "multihead": ("multihead", 0.15, 0.99, "finetuned"),
    }
    for model_id, (source_name, force, score, family) in settings.items():
        certificate_name = "mace_mp_small" if model_id == "starting" else source_name
        evaluation_name = "small" if model_id == "starting" else source_name
        path = tmp_path / "pescert_run" / f"{certificate_name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(certificate(score, model_id, family)), encoding="utf-8")
        for domain in ("mos2", "s8"):
            write_errors(
                tmp_path / f"mlip_refcalc_runs_{domain}" / evaluation_name / "errors.txt",
                force,
                0.01,
            )
        neb = tmp_path / "neb" / certificate_name / "summary.json"
        neb.parent.mkdir(parents=True, exist_ok=True)
        neb.write_text(
            json.dumps({"barrier_eV": 0.5, "reaction_energy_eV": 0.1, "converged": True}),
            encoding="utf-8",
        )
        if model_id != "starting":
            log = tmp_path / "mlip_md_runs" / source_name / "md.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            final = "0.2 nan 0.0 nan nan" if model_id == "naive" else "10.0 1 1 1 300"
            log.write_text("Time Etot Epot Ekin T\n" + final + "\n", encoding="utf-8")

    payload = MODULE.reconstruct(tmp_path)
    assert payload["audit"]["lowest_in_domain_force_error"] == "naive"
    assert payload["audit"]["highest_reference_free_certificate"] == "multihead"
    assert payload["audit"]["naive_md_status"] == "failed_nonfinite"
    assert payload["audit"]["naive_force_error_change_from_starting_fraction"] == -0.8
    assert payload["study_contract"]["independent_training_realizations_per_arm"] == 1
