"""Deterministic candidate pool construction and Anarres profile export."""

from __future__ import annotations

import hashlib
import math
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

from anarres.environments import (
    build_profile_input,
    coordinate,
    qualification_check,
    write_profile_input,
)

from .source import (
    ADAPTER_VERSION,
    CURATED_DATASET_URI,
    CURATED_LICENSE,
    DOMAIN_NAME,
    MEASUREMENT_CONTRACT_ID,
    STUDY_ROOT,
    ChemistrySourceError,
    assert_directory_excludes_heldout,
    assert_not_heldout,
    count_tiers_and_variants,
    read_json,
    read_jsonl,
    reject_mutable_revision,
    round_robin_select,
    sha256_file,
    task_difficulty_tier,
    write_json,
)

STARTING_POLICY_ID = "Qwen/Qwen3.8-27B"
STARTING_POLICY_REVISION = "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0"
CONVENTION_URI = (
    "https://github.com/anarres-organization/anarres/blob/main/"
    "experiments/ai-for-science/chemistry-retrosynthesis/CONVENTIONS.md"
)
COORDINATE_SPECS = {
    "difficulty_tier_entropy": (
        "coverage",
        "nats",
        "contextual",
        "Shannon entropy over easy, medium, and hard task tiers in the candidate pool",
    ),
    "mean_shortest_route_depth": (
        "cost",
        "reaction_steps",
        "contextual",
        "arithmetic mean shortest known route step count across candidate tasks",
    ),
    "constraint_variant_fraction": (
        "coverage",
        "fraction",
        "contextual",
        "fraction of tasks carrying a non-standard constraint variant",
    ),
    "unique_first_reaction_class_count": (
        "coverage",
        "reaction_classes",
        "contextual",
        "distinct primary disconnection reaction classes represented in the pool",
    ),
    "first_reaction_class_entropy": (
        "coverage",
        "nats",
        "contextual",
        "Shannon entropy over primary disconnection reaction classes in the pool",
    ),
    "unique_target_scaffold_fraction": (
        "coverage",
        "fraction",
        "contextual",
        "distinct target scaffold signatures divided by candidate pool size",
    ),
    "mean_target_heavy_atoms": (
        "cost",
        "heavy_atoms",
        "contextual",
        "arithmetic mean heavy-atom count across target molecules in the pool",
    ),
    "mean_depth_budget": (
        "cost",
        "max_depth_steps",
        "contextual",
        "arithmetic mean episode max_depth budget across candidate tasks",
    ),
}
_SMILES_ATOM_RE = re.compile(r"\[\d*([A-Z][a-z]?|[a-z]{1,2})[^\]]*\]|Cl|Br|[BCNOPSFIbcnops]")


def _first_reaction_class(task: dict[str, Any]) -> str:
    routes = task.get("reference_routes") or []
    steps = routes[0].get("steps") or [] if routes else []
    return str(steps[0].get("reaction_class") or "unknown") if steps else "unknown"


def _shortest_depth(task: dict[str, Any]) -> int:
    min_depth = (task.get("difficulty") or {}).get("min_depth")
    if isinstance(min_depth, int) and not isinstance(min_depth, bool):
        return min_depth
    routes = task.get("reference_routes") or []
    if routes:
        return min(len(r.get("steps") or []) for r in routes)
    return int(task.get("max_depth", 0))


def _fallback_heavy_atoms(smiles: str) -> int:
    return sum(0 if m.group(1) == "H" else 1 for m in _SMILES_ATOM_RE.finditer(smiles))


def _parse_rdkit_mol(smiles: str, *, require_rdkit: bool, purpose: str) -> Any:
    try:
        from rdkit import Chem
    except ImportError as exc:
        if require_rdkit:
            raise ChemistrySourceError(f"RDKit is required for {purpose}") from exc
        return None
    mol = Chem.MolFromSmiles(smiles)
    if mol is None and require_rdkit:
        raise ChemistrySourceError(f"invalid target SMILES for {purpose}: {smiles}")
    return mol


def _heavy_atom_count(smiles: str, *, require_rdkit: bool = False) -> int:
    mol = _parse_rdkit_mol(smiles, require_rdkit=require_rdkit, purpose="heavy-atom coordinates")
    return int(mol.GetNumHeavyAtoms()) if mol is not None else _fallback_heavy_atoms(smiles)


def _scaffold_signature(smiles: str, *, require_rdkit: bool = False) -> str:
    mol = _parse_rdkit_mol(smiles, require_rdkit=require_rdkit, purpose="Bemis-Murcko scaffolds")
    if mol is None:
        return f"smiles:{smiles}"
    from rdkit.Chem.Scaffolds import MurckoScaffold

    return MurckoScaffold.MurckoScaffoldSmiles(mol=mol) or "ACYCLIC"


def _sample_quota(rows: list[dict[str, Any]], quota: int, seed: int) -> list[dict[str, Any]]:
    if quota < 0 or len(rows) < quota:
        raise ValueError(f"cannot sample quota={quota} from {len(rows)} candidate tasks")
    ordered = sorted(rows, key=lambda r: str(r["task_id"]))
    random.Random(seed).shuffle(ordered)
    return ordered[:quota]


def _select_balanced_pool(
    train_tasks: list[dict[str, Any]], pool_size: int, seed: int
) -> list[dict[str, Any]]:
    q_easy = (pool_size + 2) // 3
    q_med = (pool_size + 1) // 3
    quotas = (("easy", q_easy), ("medium", q_med), ("hard", pool_size - q_easy - q_med))
    balanced: list[dict[str, Any]] = []
    for idx, (tier, quota) in enumerate(quotas):
        tier_rows = [r for r in train_tasks if task_difficulty_tier(r.get("difficulty")) == tier]
        balanced.extend(_sample_quota(tier_rows, quota, seed + 10 + idx))
    return balanced


def _select_constraint_pool(
    train_tasks: list[dict[str, Any]], pool_size: int, seed: int
) -> list[dict[str, Any]]:
    variants = [r for r in train_tasks if r.get("variant", "standard") != "standard"]
    if len(variants) > pool_size:
        return _sample_quota(variants, pool_size, seed + 30)
    standard = [r for r in train_tasks if r.get("variant", "standard") == "standard"]
    remaining = pool_size - len(variants)
    return list(variants) + (_sample_quota(standard, remaining, seed + 30) if remaining else [])


def _select_diverse_pool(
    train_tasks: list[dict[str, Any]],
    *,
    pool_size: int,
    seed: int,
) -> list[dict[str, Any]]:
    ordered = sorted(train_tasks, key=lambda r: str(r["task_id"]))
    random.Random(seed).shuffle(ordered)
    by_class: dict[str, list[dict[str, Any]]] = {}
    for row in ordered:
        by_class.setdefault(_first_reaction_class(row), []).append(row)
    buckets = [by_class[cls] for cls in sorted(by_class)]
    selected = round_robin_select(buckets, key_fn=lambda r: str(r["task_id"]), limit=pool_size)
    if len(selected) != pool_size:
        raise ValueError(f"diverse pool yielded {len(selected)} unique tasks, expected {pool_size}")
    return selected


def _validate_train_tasks(train_tasks: list[dict[str, Any]], pool_size: int) -> None:
    if pool_size <= 0:
        raise ValueError("pool_size must be positive")
    if len(train_tasks) < pool_size:
        raise ValueError(f"train split has fewer than {pool_size} tasks")
    for row in train_tasks:
        split = str(row.get("split", "train"))
        assert_not_heldout(split)
        if split != "train":
            raise ValueError(f"candidate pools accept only 'train' tasks, got split={split!r}")


def construct_candidate_pools(
    train_tasks: list[dict[str, Any]],
    *,
    pool_size: int = 2000,
    seed: int = 20261129,
) -> dict[str, list[dict[str, Any]]]:
    """Construct 4 equal-size deterministic candidate pools from RetroEnv-Curated train."""

    _validate_train_tasks(train_tasks, pool_size)
    easy_standard = [
        r
        for r in train_tasks
        if task_difficulty_tier(r.get("difficulty")) == "easy"
        and r.get("variant", "standard") == "standard"
    ]
    return {
        "retroenv-easy-only-2k": _sample_quota(easy_standard, pool_size, seed + 1),
        "retroenv-difficulty-balanced-2k": _select_balanced_pool(train_tasks, pool_size, seed),
        "retroenv-reaction-diverse-2k": _select_diverse_pool(
            train_tasks, pool_size=pool_size, seed=seed + 20
        ),
        "retroenv-constraint-enriched-2k": _select_constraint_pool(train_tasks, pool_size, seed),
    }


def _shannon_entropy(counts: Counter[str], total: int) -> float:
    return -sum((c / total) * math.log(c / total) for c in counts.values() if c > 0) + 0.0


def _mean_coord(values: list[int | float]) -> float:
    return round(sum(values) / len(values), 6)


def compute_pool_coordinates(
    tasks: list[dict[str, Any]], *, require_rdkit: bool = False
) -> dict[str, Any]:
    """Compute outcome-blind pre-training coordinates for one candidate pool."""

    if not tasks:
        raise ValueError("tasks must be non-empty")
    n = len(tasks)
    tiers = Counter(task_difficulty_tier(r.get("difficulty")) for r in tasks)
    class_counts = Counter(_first_reaction_class(r) for r in tasks)
    variant_flags = [int(r.get("variant", "standard") != "standard") for r in tasks]
    scaffolds = {
        _scaffold_signature(r["target_smiles"], require_rdkit=require_rdkit) for r in tasks
    }
    heavy_atoms = [
        _heavy_atom_count(r["target_smiles"], require_rdkit=require_rdkit) for r in tasks
    ]
    return {
        "difficulty_tier_entropy": round(_shannon_entropy(tiers, n), 6),
        "mean_shortest_route_depth": _mean_coord([_shortest_depth(r) for r in tasks]),
        "constraint_variant_fraction": _mean_coord(variant_flags),
        "unique_first_reaction_class_count": float(len(class_counts)),
        "first_reaction_class_entropy": round(_shannon_entropy(class_counts, n), 6),
        "unique_target_scaffold_fraction": round(len(scaffolds) / n, 6),
        "mean_target_heavy_atoms": _mean_coord(heavy_atoms),
        "mean_depth_budget": _mean_coord([int(r["max_depth"]) for r in tasks]),
    }


def pool_membership_sha256(tasks: list[dict[str, Any]]) -> str:
    payload = ("\n".join(sorted(str(r["task_id"]) for r in tasks)) + "\n").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _qualification_checks(
    source_audit: dict[str, Any], live_qualification: dict[str, Any]
) -> list[dict[str, str]]:
    source_ok = source_audit.get("non_heldout_checksums_verified") is True
    heldout_ok = (
        source_audit.get("heldout_accessed") is False
        and source_audit.get("heldout_sealed_verified") is True
        and live_qualification.get("heldout_accessed") is False
    )
    live_ok = live_qualification.get("all_checks_passed") is True
    return [
        qualification_check(
            check_id="source-qualified",
            category="source",
            status="pass" if source_ok else "fail",
            severity="error",
            summary="Pinned RetroEnv-Curated checksums verified on train and validation.",
        ),
        qualification_check(
            check_id="heldout-sealed",
            category="source",
            status="pass" if heldout_ok else "fail",
            severity="error",
            summary="Sealed 300-task heldout split remained unopened and uninspected.",
        ),
        qualification_check(
            check_id="verifier-live-qualified",
            category="verifier",
            status="pass" if live_ok else "fail",
            severity="error",
            summary="Oracle, no-op, first-step hack cap, stability, and split checks passed.",
        ),
    ]


def _build_profile_coordinates(
    coords_map: dict[str, Any], sample_count: int
) -> list[dict[str, Any]]:
    return [
        coordinate(
            name=cname,
            definition_uri=CONVENTION_URI,
            definition_revision="v1-development",
            role=role,
            value=float(coords_map[cname]),
            unit=unit,
            direction=direction,
            estimator=estimator,
            sample_count=sample_count,
        )
        for cname, (role, unit, direction, estimator) in COORDINATE_SPECS.items()
    ]


def _build_candidate_profile(
    *,
    name: str,
    tasks: list[dict[str, Any]],
    coords_map: dict[str, Any],
    digest: str,
    curated_revision: str,
    seed: int,
    qualification_records: list[dict[str, str]],
) -> dict[str, Any]:
    reject_mutable_revision(curated_revision)
    clean_rev = curated_revision.strip().removeprefix("hf:")
    return build_profile_input(
        environment_id=name,
        domain=DOMAIN_NAME,
        subject={
            "kind": "open-weights-llm",
            "id": STARTING_POLICY_ID,
            "revision": f"hf:{STARTING_POLICY_REVISION}",
        },
        producer={
            "kind": "domain-adapter",
            "id": "chemistry-retrosynthesis.retroenv",
            "revision": ADAPTER_VERSION,
        },
        source={
            "uri": CURATED_DATASET_URI,
            "revision": f"hf:{clean_rev}",
            "license": CURATED_LICENSE,
        },
        measurement_contract={
            "kind": "chemistry-retroenv-pool-profile",
            "id": MEASUREMENT_CONTRACT_ID,
            "revision": "v1",
            "repetitions": 1,
            "cost_unit": "tool_calls_and_steps",
        },
        qualification_checks=qualification_records,
        coordinates=_build_profile_coordinates(coords_map, len(tasks)),
        attributes={
            "candidate_pool": name,
            "task_count": len(tasks),
            "membership_sha256": digest,
            "selection_seed": seed,
            "train_split_name_preserved": all(
                str(r.get("split", "train")) == "train" for r in tasks
            ),
            "heldout_accessed": False,
        },
    )


SELECTION_METHODS = {
    "retroenv-easy-only-2k": (
        "Uniform random sample without replacement from easy standard train tasks (seed + 1)."
    ),
    "retroenv-difficulty-balanced-2k": (
        "Tier-stratified uniform sample of 667 easy, 667 medium, and 666 hard tasks from "
        "train (seeds +10, +11, +12)."
    ),
    "retroenv-reaction-diverse-2k": (
        "Round-robin selection across shuffled primary disconnection reaction-class buckets "
        "from train (seed + 20)."
    ),
    "retroenv-constraint-enriched-2k": (
        "All 1,200 non-standard constraint-variant train tasks plus 800 uniformly sampled "
        "standard train tasks (seed + 30)."
    ),
}


def _protocol_payload(
    *,
    seed: int,
    pool_size: int,
    candidate_summaries: dict[str, Any],
    profile_files: dict[str, str],
    train_variant_count: int = 1200,
) -> dict[str, Any]:
    return {
        "schema_version": "anarres.chemistry.prospective-protocol.v1",
        "status": "frozen_before_prospective_gpu_runs",
        "heldout_accessed": False,
        "selection_seed": seed,
        "pool_size": pool_size,
        "starting_policy": {
            "id": STARTING_POLICY_ID,
            "revision": STARTING_POLICY_REVISION,
            "revision_source": "FineEnvs/retroenv-rollouts checkpoints.json (base_model_revision)",
            "thinking": True,
            "effort": "low",
        },
        "selection_methods": _selection_methods(candidate_summaries, train_variant_count),
        "trainer_contract": {
            "algorithm": "AsyncGRPO",
            "reward": "v8-FINAL (solve >= 0.70, failure <= 0.20)",
            "kl_ablation": [0.0, 0.02],
            "development_selection_split": "validation (150 tasks)",
            "final_sealed_split": "heldout (300 tasks, one-shot only)",
        },
        "hypotheses": [
            (
                "H1: Balanced and reaction-diverse pools yield higher hard-tier pass@1 "
                "transfer than easy-only."
            ),
            (
                "H2: Constraint-enriched pool improves constrained-variant compliance "
                "without harming standard tasks."
            ),
            "H3: Nonzero KL penalty (beta=0.02) prevents late-step collapse seen in beta=0 runs.",
        ],
        "scientific_boundary": (
            "RetroEnv verifier checks frozen PaRoutes/USPTO reaction-library support and "
            "purchasable stock membership; it does not verify experimental yield, "
            "regio/stereoselectivity, or wet-lab safety."
        ),
        "candidates": candidate_summaries,
        "profile_files": profile_files,
    }


def _selection_methods(candidates: dict[str, Any], train_variant_count: int) -> dict[str, str]:
    methods = dict(SELECTION_METHODS)
    tiers = candidates["retroenv-difficulty-balanced-2k"]["tiers"]
    methods["retroenv-difficulty-balanced-2k"] = (
        f"Tier-stratified uniform sample of {tiers.get('easy', 0)} easy, "
        f"{tiers.get('medium', 0)} medium, and {tiers.get('hard', 0)} hard tasks from "
        "train (seeds +10, +11, +12)."
    )
    candidate = candidates["retroenv-constraint-enriched-2k"]
    standard = candidate["variants"].get("standard", 0)
    constrained = candidate["task_count"] - standard
    if constrained < train_variant_count:
        methods["retroenv-constraint-enriched-2k"] = (
            f"Uniform random sample of {constrained:,} non-standard constraint-variant "
            "train tasks (seed + 30)."
        )
    else:
        methods["retroenv-constraint-enriched-2k"] = (
            f"All {constrained:,} non-standard constraint-variant train tasks plus "
            f"{standard} uniformly sampled standard train tasks (seed + 30)."
        )
    return methods


def _check_export_destinations(output_profiles_dir: Path, protocol_path: Path) -> None:
    paths = [protocol_path] + [
        output_profiles_dir / f"{name}.profile-input.json" for name in SELECTION_METHODS
    ]
    for path in paths:
        assert_not_heldout(path)
        if path.exists() or path.is_symlink():
            raise ChemistrySourceError(
                f"refusing to overwrite frozen study output: {path}; use a new destination"
            )


def _source_evidence_matches(
    audit: dict[str, Any], audit_file: Path, curated_dir: Path, curated_revision: str
) -> bool:
    sources_file = audit_file.parent / "SOURCES.json"
    if not sources_file.is_file():
        return False
    artifacts = read_json(sources_file).get("artifacts", [])
    curated = next((a for a in artifacts if a.get("id") == "LiteFold/RetroEnv-Curated"), {})
    record = audit.get("file_checks", {}).get("tasks-private/train.jsonl", {})
    digest = sha256_file(curated_dir / "tasks-private" / "train.jsonl")
    return all(
        (
            curated.get("uri") == CURATED_DATASET_URI,
            curated.get("license") == CURATED_LICENSE,
            curated.get("revision") == curated_revision.strip().removeprefix("hf:"),
            record.get("status") == "verified",
            record.get("verified_match") is True,
            record.get("expected_sha256") == digest,
            record.get("observed_sha256") == digest,
        )
    )


def _load_qualification_evidence(
    source_audit_path: Path | None,
    live_qualification_path: Path | None,
    *,
    curated_dir: Path,
    curated_revision: str,
) -> list[dict[str, str]]:
    audit_file = (
        STUDY_ROOT / "SOURCE_AUDIT.json" if source_audit_path is None else source_audit_path
    )
    live_file = (
        STUDY_ROOT / "LIVE_QUALIFICATION.json"
        if live_qualification_path is None
        else live_qualification_path
    )
    if not audit_file.is_file() or not live_file.is_file():
        raise ChemistrySourceError(
            "source audit and live qualification records must exist before profile export"
        )
    audit = read_json(audit_file)
    checks = _qualification_checks(audit, read_json(live_file))
    if _source_evidence_matches(audit, audit_file, curated_dir, curated_revision):
        return checks
    for check in checks:
        if check["check_id"] in ("source-qualified", "verifier-live-qualified"):
            check["status"] = "fail"
            check["summary"] = (
                "Current training source does not match the audit's pinned identity and checksum."
            )
    return checks


def export_prospective_study(
    *,
    curated_dir: Path,
    curated_revision: str,
    output_profiles_dir: Path,
    protocol_path: Path,
    pool_size: int = 2000,
    seed: int = 20261129,
    require_rdkit: bool = True,
    source_audit_path: Path | None = None,
    live_qualification_path: Path | None = None,
) -> dict[str, Any]:
    """Build 4 candidate pools, write Anarres profile inputs, and save frozen protocol."""

    assert_directory_excludes_heldout(curated_dir)
    _check_export_destinations(output_profiles_dir, protocol_path)
    qualification_records = _load_qualification_evidence(
        source_audit_path,
        live_qualification_path,
        curated_dir=curated_dir,
        curated_revision=curated_revision,
    )
    train_tasks = read_jsonl(curated_dir / "tasks-private" / "train.jsonl")
    pools = construct_candidate_pools(train_tasks, pool_size=pool_size, seed=seed)
    output_profiles_dir.mkdir(parents=True, exist_ok=True)
    candidate_summaries: dict[str, Any] = {}
    profile_files: dict[str, str] = {}
    for name, tasks in pools.items():
        coords_map = compute_pool_coordinates(tasks, require_rdkit=require_rdkit)
        digest = pool_membership_sha256(tasks)
        profile = _build_candidate_profile(
            name=name,
            tasks=tasks,
            coords_map=coords_map,
            digest=digest,
            curated_revision=curated_revision,
            seed=seed,
            qualification_records=qualification_records,
        )
        out_path = output_profiles_dir / f"{name}.profile-input.json"
        write_profile_input(out_path, profile, force=False)
        profile_files[name] = out_path.name
        tiers, variants = count_tiers_and_variants(tasks)
        candidate_summaries[name] = {
            "task_count": len(tasks),
            "membership_sha256": digest,
            "tiers": tiers,
            "variants": variants,
            "coordinates": coords_map,
            "profile_file": out_path.name,
        }
    protocol = _protocol_payload(
        seed=seed,
        pool_size=pool_size,
        candidate_summaries=candidate_summaries,
        profile_files=profile_files,
        train_variant_count=sum(r.get("variant", "standard") != "standard" for r in train_tasks),
    )
    write_json(protocol_path, protocol)
    return protocol
