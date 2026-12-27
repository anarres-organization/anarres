#!/usr/bin/env python3
"""Recheck every generated answer from its saved raw generation with the current check.py.

usage: recheck.py RESULTS_JSONL TASKS_JSONL BUILT_ROOT OUT_JSONL
Rows whose generation failed (infra at the generation stage) are copied through unchanged.
"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from check import check, parse_answer

results, tasks_path, built, out = map(Path, sys.argv[1:5])
built = built.resolve()
tasks = {json.loads(l)["task_id"]: json.loads(l) for l in tasks_path.read_text().splitlines()}
rows = [json.loads(l) for l in results.read_text().splitlines()]
latest = {}
for r in rows:  # keep the last row per (task, sample); infra rows may have been retried
    latest[(r["task_id"], r["sample"])] = r
gens = results.parent / "gens"
KEEP = ["task_id", "benchmark_id", "spec", "sample", "finish_reason", "completion_tokens", "prompt_tokens", "gen_seconds"]

def redo(r):
    base = {k: r[k] for k in KEEP if k in r}
    g = gens / f"{r['task_id'].replace(':', '__').replace('/', '~')}__s{r['sample']}.json"
    if not g.exists():
        return {**base, "status": r["status"], "stage": r.get("stage"), "detail": r.get("detail")}
    gen = json.loads(g.read_text())
    parsed = parse_answer(gen["content"])
    if gen.get("finish_reason") == "length":
        return {**base, "status": "truncated"}
    if not parsed["ok"]:
        return {**base, "status": "format_error"}
    t = tasks[r["task_id"]]
    thm = f"{parsed['kind']}_{t['bare']}"
    res = check(built / t["benchmark_id"].replace("/", "__"), t["proof_file"], thm, parsed["aux"], parsed["proof"],
                t["trusted_axioms"], imports=parsed["imports"], spec=t["spec"])
    return {**base, "decision": parsed["kind"], **res}

with ThreadPoolExecutor(16) as pool:
    new = list(pool.map(redo, latest.values()))
out.write_text("".join(json.dumps(r) + "\n" for r in new))
from collections import Counter
print(len(new), Counter(r["status"] for r in new))
flips = Counter((r["status"], n["status"]) for r, n in zip(latest.values(), new) if r["status"] != n["status"])
print("run-vs-recheck status changes:", dict(flips))
