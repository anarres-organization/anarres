#!/usr/bin/env python3
"""Summarize one-specification results (rechecked rows) against the selection band.

usage: analyze.py RECHECKED_JSONL TASKS_JSONL --regrade REGRADE_JSONL --samples K [--json OUT]
Only samples < K count. A fast pass counts only when Vero's grader confirms it (vero_status 'passed'); a fast pass
Vero rejects becomes 'vero_rejected' (a failure); a regrade infrastructure error makes the row unscored. A fast pass
with no regrade row is a hard error. Missing (task, sample) rows are counted as infrastructure.
Signal density rho and coverage H follow the mathematics study's definitions on binary rewards
(absolute leave-one-out advantage mass per generated token, and the effective share of prompts carrying
that mass), without that study's loss-contract admission filter.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

SCORED = {"passed", "compile_error", "axiom_violation", "tainted", "format_error", "truncated", "lean_timeout",
          "lean_crash", "bad_import", "vero_rejected"}
INFRA = {"infra_error"}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("tasks")
    ap.add_argument("--samples", type=int, required=True)
    ap.add_argument("--regrade", required=True)
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    tasks = {json.loads(l)["task_id"]: json.loads(l) for l in Path(a.tasks).read_text().splitlines()}
    rows = [json.loads(l) for l in Path(a.rows).read_text().splitlines()]
    rows = [r for r in rows if r["sample"] < a.samples]
    latest = {}
    for r in rows:
        latest[(r["task_id"], r["sample"])] = r
    rows = list(latest.values())
    vero = {}
    for line in Path(a.regrade).read_text().splitlines():
        g = json.loads(line)
        vero[(g["task_id"], g["sample"])] = g["vero_status"]
    for r in rows:
        if r["status"] != "passed":
            continue
        v = vero.get((r["task_id"], r["sample"]))
        if v is None:
            raise SystemExit(f"fast pass without a regrade row: {r['task_id']} s{r['sample']}")
        if v == "regrade_infra_error":
            r["status"], r["detail"] = "infra_error", "Vero regrade infrastructure error"
        elif v != "passed":
            r["status"], r["vero_status"] = "vero_rejected", v
    present = {(r["task_id"], r["sample"]) for r in rows}
    for t in tasks:
        for k in range(a.samples):
            if (t, k) not in present:
                rows.append({"task_id": t, "benchmark_id": tasks[t]["benchmark_id"], "sample": k,
                             "status": "infra_error", "detail": "missing row"})
    unknown = Counter(r["status"] for r in rows if r["status"] not in SCORED | INFRA)
    if unknown:
        raise SystemExit(f"unclassified statuses: {unknown}")
    scored = [r for r in rows if r["status"] in SCORED]
    infra = [r for r in rows if r["status"] in INFRA]
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in scored:
        groups[r["task_id"]].append(r)

    def summary(subset_ids: set[str] | None) -> dict:
        g = {t: v for t, v in groups.items() if subset_ids is None or t in subset_ids}
        trials = [r for v in g.values() for r in v]
        k = sum(r["status"] == "passed" for r in trials)
        n = len(trials)
        mixed = [t for t, v in g.items() if 0 < sum(r["status"] == "passed" for r in v) < len(v)]
        always = [t for t, v in g.items() if all(r["status"] == "passed" for r in v)]
        tokens = sum((r.get("completion_tokens") or 0) for r in trials)
        masses = []
        for v in g.values():
            rew = [1.0 if r["status"] == "passed" else 0.0 for r in v]
            m = len(rew)
            if m < 2:
                continue
            s = sum(rew)
            masses.append(sum(abs(x - (s - x) / (m - 1)) for x in rew))
        total = sum(masses)
        rho = 1e6 * total / tokens if tokens else 0.0
        if total > 0:
            ps = [x / total for x in masses if x > 0]
            H = math.exp(-sum(p * math.log(p) for p in ps)) / max(1, len(g))
        else:
            H = 0.0
        lo, hi = wilson(k, n)
        return {"specifications": len(g), "trials": n, "passed": k, "pass_rate": k / n if n else 0.0,
                "pass_rate_wilson95": [lo, hi], "mixed_groups": len(mixed), "always_pass_groups": len(always),
                "generated_tokens": tokens, "rho": rho, "H": H}

    overall = summary(None)
    by_bench = {}
    for b in sorted({t["benchmark_id"] for t in tasks.values()}):
        by_bench[b] = summary({t for t, x in tasks.items() if x["benchmark_id"] == b})
    status = Counter(r["status"] for r in rows)
    kinds = Counter((r.get("decision"), r["status"] == "passed") for r in scored if r.get("decision"))
    trunc = status.get("truncated", 0) / max(1, len(scored))
    infra_rate = len(infra) / max(1, len(rows))
    band = {
        "infra_rate_at_most_5pct": infra_rate <= 0.05,
        "pass_rate_in_1_to_80pct": 0.01 <= overall["pass_rate"] <= 0.80,
        "mixed_groups_at_least_8": overall["mixed_groups"] >= 8,
    }
    out = {"rows": len(rows), "statuses": dict(status), "infra_rate": infra_rate, "truncation_rate": trunc,
           "decisions": {f"{d}:{'pass' if p else 'fail'}": c for (d, p), c in kinds.items()},
           "overall": overall, "by_benchmark": by_bench, "band": band, "in_band": all(band.values()),
           "samples_counted": a.samples, "expected_rows": len(tasks) * a.samples,
           "vero_confirmed_passes": sum(1 for r in rows if r["status"] == "passed"),
           "vero_rejected": sum(1 for r in rows if r["status"] == "vero_rejected"),
           "incomplete_groups": sum(1 for t in tasks if len(groups.get(t, [])) < a.samples)}
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
