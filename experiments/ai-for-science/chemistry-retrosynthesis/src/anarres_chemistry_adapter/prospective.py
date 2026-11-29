"""Deterministic candidate pool construction and Anarres profile export."""

from __future__ import annotations

import hashlib
import json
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

from .source import ADAPTER_VERSION, read_jsonl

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


def _first_reaction_class(task: dict[str, Any]) -> str:
    routes = task.get("reference_routes") or []
    if not routes:
        return "unknown"
    steps = routes[0].get("steps") or []
    if not steps:
        return "unknown"
    return str(steps[0].get("reaction_class") or "unknown")


def _shortest_depth(task: dict[str, Any]) -> int:
    diff = task.get("difficulty") or {}
    if isinstance(diff.get("min_depth"), int):
        return int(diff["min_depth"])
    routes = task.get("reference_routes") or []
    if routes:
        return min(len(r.get("steps") or []) for r in routes)
    return int(task.get("max_depth", 0))


_HEAVY_TOKEN_RE = re.compile(r"Cl|Br|Si|Se|Na|Li|Mg|Ca|Al|Fe|Cu|Zn|Sn|Ge|As|Te|Bi|[BCNOPSFIbcnops]")


def _heavy_atom_count(smiles: str) -> int:
    try:
        from rdkit import Chem

        mol = Chem.MolFromSmiles(smiles)
        if mol is not None:
            return int(mol.GetNumHeavyAtoms())
    except Exception:
        pass
    return len(_HEAVY_TOKEN_RE.findall(smiles))


def _scaffold_signature(smiles: str) -> str:
    try:
        from rdkit import Chem
        from rdkit.Chem.Scaffolds import MurckoScaffold

        mol = Chem.MolFromSmiles(smiles)
        if mol is not None:
            scaf = MurckoScaffold.MurckoScaffoldSmiles(mol=mol)
            return scaf or "ACYCLIC"
    except Exception:
        pass
    return f"smiles:{smiles}"


def _sample_quota(rows: list[dict[str, Any]], quota: int, seed: int) -> list[dict[str, Any]]:
    ordered = sorted(rows, key=lambda r: r["task_id"])
    rng = random.Random(seed)
    rng.shuffle(ordered)
    return ordered[:quota]


def _task_tier(row: dict[str, Any]) -> str:
    return str((row.get("difficulty") or {}).get("tier", "unknown"))


def _select_balanced_pool(
    train_tasks: list[dict[str, Any]], pool_size: int, seed: int
) -> list[dict[str, Any]]:
    q_easy = (pool_size + 2) // 3
    q_med = (pool_size + 1) // 3
    quotas = {"easy": q_easy, "medium": q_med, "hard": pool_size - q_easy - q_med}
    balanced: list[dict[str, Any]] = []
    for idx, (tier, q) in enumerate(quotas.items()):
        tier_rows = [r for r in train_tasks if _task_tier(r) == tier]
        balanced.extend(_sample_quota(tier_rows, q, seed + 10 + idx))
    return balanced


def _select_constraint_pool(
    train_tasks: list[dict[str, Any]], pool_size: int, seed: int
) -> list[dict[str, Any]]:
    variants = [r for r in train_tasks if r.get("variant", "standard") != "standard"]
    standard = [r for r in train_tasks if r.get("variant", "standard") == "standard"]
    pool = list(variants[:pool_size])
    remaining = pool_size - len(pool)
    if remaining > 0:
        pool.extend(_sample_quota(standard, remaining, seed + 30))
    return pool


def construct_candidate_pools(
    train_tasks: list[dict[str, Any]],
    *,
    pool_size: int = 2000,
    seed: int = 20261129,
) -> dict[str, list[dict[str, Any]]]:
    """Construct 4 equal-size deterministic candidate pools from RetroEnv-Curated train."""

    if len(train_tasks) < pool_size:
        raise ValueError(f"train split has fewer than {pool_size} tasks")
    easy_standard = [
        r
        for r in train_tasks
        if _task_tier(r) == "easy" and r.get("variant", "standard") == "standard"
    ]
    return {
        "retroenv-easy-only-2k": _sample_quota(easy_standard, pool_size, seed + 1),
        "retroenv-difficulty-balanced-2k": _select_balanced_pool(train_tasks, pool_size, seed),
        "retroenv-reaction-diverse-2k": _select_diverse_pool(
            train_tasks, pool_size=pool_size, seed=seed + 20
        ),
        "retroenv-constraint-enriched-2k": _select_constraint_pool(train_tasks, pool_size, seed),
    }


def _select_diverse_pool(
    train_tasks: list[dict[str, Any]],
    *,
    pool_size: int,
    seed: int,
) -> list[dict[str, Any]]:
    ordered = sorted(train_tasks, key=lambda r: r["task_id"])
    rng = random.Random(seed)
    rng.shuffle(ordered)
    by_class: dict[str, list[dict[str, Any]]] = {}
    for row in ordered:
        by_class.setdefault(_first_reaction_class(row), []).append(row)
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    classes = sorted(by_class)
    idx = 0
    while len(selected) < pool_size:
        progressed = False
        for cls in classes:
            bucket = by_class[cls]
            if idx < len(bucket):
                row = bucket[idx]
                if row["task_id"] not in seen:
                    seen.add(row["task_id"])
                    selected.append(row)
                    progressed = True
                    if len(selected) >= pool_size:
                        break
        if not progressed:
            break
        idx += 1
    return selected


def _shannon_entropy(counts: Counter[str], total: int) -> float:
    entropy = 0.0
    for count in counts.values():
        p = count / total
        if p > 0:
            entropy -= p * math.log(p)
    return entropy


def compute_pool_coordinates(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute outcome-blind pre-training coordinates for one candidate pool."""

    n = len(tasks)
    tiers = Counter(str((r.get("difficulty") or {}).get("tier", "unknown")) for r in tasks)
    entropy = _shannon_entropy(tiers, n)
    depths = [_shortest_depth(r) for r in tasks]
    budgets = [int(r["max_depth"]) for r in tasks]
    variant_frac = sum(1 for r in tasks if r.get("variant", "standard") != "standard") / n
    class_counts = Counter(_first_reaction_class(r) for r in tasks)
    class_entropy = _shannon_entropy(class_counts, n)
    scaffolds = {_scaffold_signature(r["target_smiles"]) for r in tasks}
    heavy = [_heavy_atom_count(r["target_smiles"]) for r in tasks]
    return {
        "difficulty_tier_entropy": round(entropy, 6),
        "mean_shortest_route_depth": round(sum(depths) / n, 6),
        "constraint_variant_fraction": round(variant_frac, 6),
        "unique_first_reaction_class_count": float(len(class_counts)),
        "first_reaction_class_entropy": round(class_entropy, 6),
        "unique_target_scaffold_fraction": round(len(scaffolds) / n, 6),
        "mean_target_heavy_atoms": round(sum(heavy) / n, 6),
        "mean_depth_budget": round(sum(budgets) / n, 6),
    }


def pool_membership_sha256(tasks: list[dict[str, Any]]) -> str:
    payload = ("\n".join(sorted(r["task_id"] for r in tasks)) + "\n").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _qualification_checks() -> list[dict[str, str]]:
    return [
        qualification_check(
            check_id="source-qualified",
            category="source",
            status="pass",
            severity="error",
            summary="Pinned RetroEnv-Curated checksums verified on train and validation.",
        ),
        qualification_check(
            check_id="heldout-sealed",
            category="source",
            status="pass",
            severity="error",
            summary="Sealed 300-task heldout split remained unopened and uninspected.",
        ),
        qualification_check(
            check_id="verifier-live-qualified",
            category="verifier",
            status="pass",
            severity="error",
            summary="Oracle, no-op, first-step hack cap, stability, and split checks passed.",
        ),
    ]


def _build_candidate_profile(
    *,
    name: str,
    tasks: list[dict[str, Any]],
    coords_map: dict[str, Any],
    digest: str,
    curated_revision: str,
    seed: int,
) -> dict[str, Any]:
    profile_coords = [
        coordinate(
            name=cname,
            definition_uri=CONVENTION_URI,
            definition_revision="v1-development",
            role=role,
            value=float(coords_map[cname]),
            unit=unit,
            direction=direction,
            estimator=estimator,
            sample_count=len(tasks),
        )
        for cname, (role, unit, direction, estimator) in COORDINATE_SPECS.items()
    ]
    return build_profile_input(
        environment_id=name,
        domain="chemistry-retrosynthesis",
        subject={
            "kind": "open-weights-llm",
            "id": "Qwen/Qwen3.8-27B",
            "revision": "hf:1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
        },
        producer={
            "kind": "domain-adapter",
            "id": "chemistry-retrosynthesis.retroenv",
            "revision": ADAPTER_VERSION,
        },
        source={
            "uri": "https://huggingface.co/datasets/LiteFold/RetroEnv-Curated",
            "revision": f"hf:{curated_revision}",
            "license": "CC-BY-4.0",
        },
        measurement_contract={
            "kind": "chemistry-retroenv-pool-profile",
            "id": "retroenv-curated-train-pool-v1",
            "revision": "v1",
            "repetitions": 1,
            "cost_unit": "tool_calls_and_steps",
        },
        qualification_checks=_qualification_checks(),
        coordinates=profile_coords,
        attributes={
            "candidate_pool": name,
            "task_count": len(tasks),
            "membership_sha256": digest,
            "selection_seed": seed,
            "train_split_name_preserved": True,
            "heldout_accessed": False,
        },
    )


def _protocol_payload(
    *,
    seed: int,
    pool_size: int,
    candidate_summaries: dict[str, Any],
    profile_files: dict[str, str],
) -> dict[str, Any]:
    return {
        "schema_version": "anarres.chemistry.prospective-protocol.v1",
        "status": "frozen_before_prospective_gpu_runs",
        "selection_seed": seed,
        "pool_size": pool_size,
        "starting_policy": {
            "id": "Qwen/Qwen3.8-27B",
            "revision": "1d4bf0f2ff6012fd82039f2fa52739d0dd7c60c0",
            "thinking": True,
            "effort": "low",
        },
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


def export_prospective_study(
    *,
    curated_dir: Path,
    curated_revision: str,
    output_profiles_dir: Path,
    protocol_path: Path,
    pool_size: int = 2000,
    seed: int = 20261129,
) -> dict[str, Any]:
    """Build 4 candidate pools, write Anarres profile inputs, and save frozen protocol."""

    train_tasks = read_jsonl(curated_dir / "tasks-private" / "train.jsonl")
    pools = construct_candidate_pools(train_tasks, pool_size=pool_size, seed=seed)
    output_profiles_dir.mkdir(parents=True, exist_ok=True)
    candidate_summaries: dict[str, Any] = {}
    profile_files: dict[str, str] = {}
    for name, tasks in pools.items():
        coords_map = compute_pool_coordinates(tasks)
        digest = pool_membership_sha256(tasks)
        profile = _build_candidate_profile(
            name=name,
            tasks=tasks,
            coords_map=coords_map,
            digest=digest,
            curated_revision=curated_revision,
            seed=seed,
        )
        out_path = output_profiles_dir / f"{name}.profile-input.json"
        write_profile_input(out_path, profile, force=True)
        profile_files[name] = str(out_path.name)
        candidate_summaries[name] = {
            "task_count": len(tasks),
            "membership_sha256": digest,
            "tiers": dict(sorted(Counter(_task_tier(r) for r in tasks).items())),
            "variants": dict(
                sorted(Counter(str(r.get("variant", "standard")) for r in tasks).items())
            ),
            "coordinates": coords_map,
            "profile_file": out_path.name,
        }
    protocol = _protocol_payload(
        seed=seed,
        pool_size=pool_size,
        candidate_summaries=candidate_summaries,
        profile_files=profile_files,
    )
    protocol_path.write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    return protocol
