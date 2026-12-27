"""Regenerate every number in README.md from the compact rows in ``results/``.

usage: python summarize.py

One row is one trial: one answer to one specification. Rows are in completion order (runners append each row
as its answer finishes). A trial counts as a pass only when the fast check
passed and Vero's grader confirmed it. Intervals are given two ways: a Wilson interval that treats trials as
independent, and a percentile bootstrap that resamples specifications (the independent unit; 2,000 resamples,
seed 0). Usable signal density (rho) and effective coverage (H) follow the mathematics study's definitions on
binary rewards: absolute leave-one-out advantage mass per million generated tokens, and the effective share of
specifications carrying that mass.
"""

from __future__ import annotations

import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent / "results"


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (HERE / name).read_text().splitlines()]


def passed(row: dict) -> bool:
    if row["status_source"].startswith("rechecked; every fast pass"):
        return row["status"] == "passed" and row["vero_status"] == "passed"
    return row["status"] == "passed"  # fast check only (V1, V3)


def groups_of(rows: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["task_id"]].append(row)
    return groups


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, d = k / n, 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - h) / d, (c + h) / d


def spec_bootstrap(groups: dict[str, list[dict]], reps: int = 2000) -> tuple[float, float]:
    rng = random.Random(0)
    cells = [(sum(passed(r) for r in g), len(g)) for g in groups.values()]
    rates = []
    for _ in range(reps):
        draw = [cells[rng.randrange(len(cells))] for _ in cells]
        rates.append(sum(k for k, _ in draw) / sum(n for _, n in draw))
    rates.sort()
    return rates[int(0.025 * reps)], rates[int(0.975 * reps) - 1]


def summary(rows: list[dict]) -> dict:
    groups = groups_of(rows)
    k, n = sum(passed(r) for r in rows), len(rows)
    tokens = sum(r["completion_tokens"] or 0 for r in rows)
    masses = []
    for group in groups.values():
        rewards = [1.0 if passed(r) else 0.0 for r in group]
        m, s = len(rewards), sum(rewards)
        if m > 1:
            masses.append(sum(abs(x - (s - x) / (m - 1)) for x in rewards))
    total = sum(masses)
    shares = [x / total for x in masses if x > 0] if total else []
    lo, hi = wilson(k, n)
    blo, bhi = spec_bootstrap(groups)
    return {
        "specifications": len(groups),
        "trials": n,
        "passed": k,
        "pass_rate": round(k / n, 4),
        "wilson95_trials": [round(lo, 4), round(hi, 4)],
        "bootstrap95_specifications": [round(blo, 4), round(bhi, 4)],
        "mixed": sum(1 for g in groups.values() if 0 < sum(passed(r) for r in g) < len(g)),
        "always_pass": sum(1 for g in groups.values() if all(passed(r) for r in g)),
        "tokens": tokens,
        "rho": round(1e6 * total / tokens, 3) if tokens else 0.0,
        "H": round(math.exp(-sum(p * math.log(p) for p in shares)) / len(groups), 5)
        if shares
        else 0.0,
    }


def describe(rows: list[dict]) -> None:
    print("  statuses:", dict(Counter(r["status"] for r in rows)))
    print(
        "  Vero on fast passes:",
        dict(Counter(r["vero_status"] for r in rows if r["status"] == "passed")),
    )
    print(
        "  Vero on regraded failures:",
        dict(
            Counter(r["vero_status"] for r in rows if r["status"] != "passed" and r["vero_status"])
        ),
    )
    print(
        "  decisions (decision, passed):",
        dict(Counter((r["decision"], passed(r)) for r in rows if r["decision"])),
    )
    print("  taint reasons:", dict(Counter(r["taint_reason"] for r in rows if r["taint_reason"])))
    trunc = [r for r in rows if r["status"] == "truncated"]
    print(
        "  truncated:",
        len(trunc),
        "completion tokens:",
        dict(Counter(r["completion_tokens"] for r in trunc)),
    )
    print("  reasoning empty in", sum(r["reasoning_empty"] for r in rows), "of", len(rows))
    compile_errors = [r for r in rows if r["status"] == "compile_error"]
    print(
        "  compile errors:",
        len(compile_errors),
        "| using Mathlib or Aesop syntax:",
        sum(r["uses_mathlib_or_aesop_syntax"] for r in compile_errors),
        "| declaring a helper with lemma:",
        sum(r["declares_lemma"] for r in compile_errors),
    )


def by_repository(rows: list[dict]) -> None:
    repos = defaultdict(list)
    for r in rows:
        repos[r["task_id"].split(":")[0]].append(r)
    for repo in sorted(repos):
        sub = repos[repo]
        fixed = [r for r in sub if r["fixed_proof_spec"]]
        other = [r for r in sub if not r["fixed_proof_spec"]]
        s, so = summary(sub), summary(other) if other else {"passed": 0, "trials": 0, "mixed": 0}
        print(
            f"    {repo}: {s['passed']}/{s['trials']} passed, {s['mixed']} mixed; fixed-proof specifications "
            f"{len(groups_of(fixed))}; other specifications {so['passed']}/{so['trials']} passed, {so['mixed']} mixed"
        )


def report(title: str, rows: list[dict]) -> None:
    print(f"\n{title}")
    print("  all specifications:      ", summary(rows))
    print("  fixed-proof specifications:", summary([r for r in rows if r["fixed_proof_spec"]]))
    print("  other specifications:    ", summary([r for r in rows if not r["fixed_proof_spec"]]))
    describe(rows)
    by_repository(rows)


def matched_thinking_comparison() -> None:
    on = {(r["task_id"], r["sample"]): r for r in load("v1-thinking-on-dev-rows.jsonl")}
    off = {(r["task_id"], r["sample"]): r for r in load("dev-thinking-off-rows.jsonl")}
    keys = [k for k in on if k in off]
    print(
        "\nThinking on (V1) against thinking off (development check), same specification and sample index:"
    )
    for name, rows in (("on", on), ("off", off)):
        k = sum(passed(rows[key]) for key in keys)
        t = sum(rows[key]["completion_tokens"] or 0 for key in keys)
        print(f"  thinking {name}: {k}/{len(keys)} passed, {t} generated tokens")


def main() -> None:
    report(
        "V4: frozen screen, 13 pool repositories, 4 samples (Qwen3.8-27B, thinking off)",
        load("v4-rows.jsonl"),
    )
    report(
        "Development check: 4 held-out repositories, 2 samples (Qwen3.8-27B, thinking off)",
        load("dev-thinking-off-rows.jsonl"),
    )
    report(
        "Qwen3-8B development check: 4 held-out repositories, 2 samples (thinking off)",
        load("dev-qwen3-8b-rows.jsonl"),
    )
    v3 = load("v3-thinking-on-rows.jsonl")
    print(
        "\nV3 (thinking on, paused; fast check only):",
        len(v3),
        "trials",
        dict(Counter(r["status"] for r in v3)),
    )
    print("  first 110 trials in completion order:", dict(Counter(r["status"] for r in v3[:110])))
    print("  passes after the first 215 trials:", sum(r["status"] == "passed" for r in v3[215:]))
    matched_thinking_comparison()
    for name in ("pool", "lifecycle"):
        rows = load(f"fixed-proof-baseline.{name}.jsonl")
        print(
            f"Fixed proof on the {name} repositories: {sum(r['status'] == 'passed' for r in rows)} of {len(rows)}"
        )


if __name__ == "__main__":
    main()
