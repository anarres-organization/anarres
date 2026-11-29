#!/usr/bin/env python3
"""Build the measurement plan for the Mochi RL data campaign."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CANDIDATES = ROOT / "MOCHI_RL_CAMPAIGN_CANDIDATES.json"
CUTOFF = ROOT / "MOCHI_RL_CAMPAIGN_CUTOFF_V2.json"
OUTPUT = ROOT / "MOCHI_STARTING_POLICY_PROBE_PLAN.json"


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected object in {path}")
    return value


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    candidate_artifact = read_object(CANDIDATES)
    cutoff = read_object(CUTOFF)
    candidates = {row["candidate_id"]: row for row in candidate_artifact["candidates"]}
    development_ids = sorted(row["candidate_id"] for row in cutoff["observed_outcomes"])
    development_sources = sorted(
        set().union(*(set(candidates[candidate_id]["sources"]) for candidate_id in development_ids))
    )
    development_source_set = set(development_sources)
    target_candidates = []
    for candidate_id, candidate in sorted(candidates.items()):
        if candidate_id in development_ids:
            continue
        sources = set(candidate["sources"])
        target_candidates.append(
            {
                "candidate_id": candidate_id,
                "source_count": len(sources),
                "represented_source_count": len(sources & development_source_set),
                "new_sources": sorted(sources - development_source_set),
            }
        )
    target_candidates.sort(
        key=lambda row: (len(row["new_sources"]), row["source_count"], row["candidate_id"])
    )

    prompt_groups_per_source = 16
    attempts_per_prompt_group = 8
    return {
        "artifact": "anarres_mochi_starting_policy_probe_plan_v1",
        "status": "proposed_not_executed",
        "inputs": {
            "candidates_sha256": digest(CANDIDATES),
            "cutoff_sha256": digest(CUTOFF),
        },
        "starting_policy": {
            **cutoff["campaign_initializer"],
            "required_identity": [
                "immutable model manifest and SHA-256 digest",
                "tokenizer revision and digest",
                "sampler, decoding, tool, verifier, and runtime revisions",
            ],
        },
        "development_panel": {
            "candidate_ids": development_ids,
            "candidate_count": len(development_ids),
            "source_ids": development_sources,
            "source_count": len(development_sources),
        },
        "probe_bank": {
            "unit": "prompt group",
            "prompt_groups_per_source": prompt_groups_per_source,
            "attempts_per_prompt_group": attempts_per_prompt_group,
            "planned_prompt_groups": prompt_groups_per_source * len(development_sources),
            "planned_attempts": (
                prompt_groups_per_source * attempts_per_prompt_group * len(development_sources)
            ),
            "selection_rule": (
                "For each qualified source, rank eligible prompt groups by "
                "SHA-256(selection seed, source id, prompt-group id) and take the fixed prefix."
            ),
            "selection_seed": 20261129,
            "no_optimizer_updates": True,
            "shared_evidence_rule": (
                "Generate each source-level attempt once and reweight the same evidence for every "
                "candidate. Do not rerun a prompt because a candidate outcome is favorable."
            ),
        },
        "measurements": [
            "starting-policy success rate",
            "mixed-outcome prompt-group rate",
            "admitted advantage mass per million generated tokens",
            "effective prompt-group coverage",
            "response-admission rate and advantage-weighted survival",
            "mean and upper-tail generated tokens",
            "verifier failures by source",
            "infrastructure failures by source",
            "target and protected-capability coverage without target outcomes",
        ],
        "validity_gates": [
            (
                "the exact campaign initializer passes a matched Micro210 evaluation without "
                "imputing missing scores"
            ),
            (
                "every source revision, license, task identity, verifier, and qualification "
                "rule is pinned"
            ),
            (
                "at least 90 percent of selected prompt groups retain all eight scientifically "
                "valid attempts"
            ),
            "at least 95 percent of attempts retain generated-token and admission telemetry",
            "verifier and infrastructure failures remain separate from scientific failures",
            "no optimizer update occurs during measurement",
        ],
        "candidate_aggregation": (
            "Apply each mixture's frozen source weights to the source-level records. Recompute "
            "coverage from weighted prompt-group advantage mass rather than averaging source "
            "coverage."
        ),
        "target_selection": {
            "rule": (
                "Among candidates unopened at the cutoff, first require every source to pass "
                "current qualification. Then minimize new sources outside the development probe "
                "bank, minimize total source count, and break ties by candidate id."
            ),
            "candidate_count": len(target_candidates),
            "metadata_only_ranking_top_10": target_candidates[:10],
            "selected_candidate": None,
            "reason_selection_is_deferred": (
                "The best metadata-only candidate contains a source with a documented verifier "
                "defect. Source qualification must run before a target is frozen."
            ),
            "source_qualification_evidence": (
                "https://github.com/marin-community/marin-logbooks/issues/91"
                "#issuecomment-7246490961"
            ),
        },
        "model_ladder": [
            "campaign base-rate and source-overlap baselines",
            "compact structured model using the probe measurements",
            "record-conditioned cross-domain model using the same normalized record",
        ],
        "advancement_gate": {
            "evaluation": "complete-candidate holdouts over the seven development mixtures",
            "requirements": [
                "ordering accuracy above 50 percent",
                "absolute error below the campaign base-rate baseline",
                "lower allocation regret than retaining the incumbent",
                "calibrated abstention when support or measurement validity is insufficient",
            ],
            "stronger_model_policy": (
                "Use a larger or multimodal model only after the structured record is complete "
                "and the same blinded holdouts show an improvement."
            ),
        },
        "repository_work": {
            "marin": [
                (
                    "add or reuse a measurement-only entry point that loads the exact initializer "
                    "and cannot update weights"
                ),
                (
                    "retain source id, prompt-group id, all repeated outcomes, admission, token "
                    "cost, and failure class"
                ),
                "finish the forward telemetry repair before launching the probe bank",
            ],
            "marin-logbooks": [
                (
                    "publish the immutable run receipt, artifact references, hashes, coverage, "
                    "and failure accounting"
                ),
                "do not publish candidate training outcomes until the Anarres prediction is frozen",
            ],
            "anarres": [
                "validate and aggregate the released probe records",
                "fit the model ladder under complete-candidate holdouts",
                (
                    "freeze the target, predictions, uncertainty, regression risks, and "
                    "abstention before scoring"
                ),
            ],
        },
        "claim_boundary": (
            "This artifact plans measurement; it does not claim that a probe ran or that an "
            "unopened candidate can already be ranked."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    encoded = json.dumps(build(), indent=2, sort_keys=True) + "\n"
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != encoded:
            raise SystemExit(f"stale artifact: {OUTPUT}")
        return
    OUTPUT.write_text(encoded, encoding="utf-8")


if __name__ == "__main__":
    main()
