#!/usr/bin/env python3
"""Positive and negative controls for check.py using GPT-5.6 Sol's grader-passed proofs (v2 measurement r01).

usage: controls.py SOLCTL_DIR BUILT_ROOT TASKS_JSONL OUT_JSON
"""
import json, re, sys, random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from check import check

DIRS = {"primepy": "primepy-proof-sol-v2-r01", "piggybank-v2": "piggybank-v2-proof-sol-v2-r01",
        "verified-bitmasks": "verified-bitmasks-proof-sol-v2-r01", "arithmetic-v2": "arithmetic-v2-proof-sol-v2-r01"}

def slot(text, key, thm=None):
    d = f" def={re.escape(thm)}" if thm else ""
    m = re.search(rf"-- !benchmark @start {key}{d}[^\n]*\n(.*?)-- !benchmark @end {key}{d}\n", text, re.S)
    return None if m is None else m.group(1)

solctl, built, tasks_path, out = map(Path, sys.argv[1:5])
tasks = {json.loads(l)["task_id"]: json.loads(l) for l in tasks_path.read_text().splitlines()}
jobs = []
for bench, d in DIRS.items():
    report = json.loads((solctl / d / "report.json").read_text())
    for spec in report["specs"]:
        if spec["status"] != "passed":
            continue
        task = tasks[f"{bench}:{spec['module']}:{spec['spec']}"]
        text = (solctl / d / "Proof" / (spec["module"].split("/")[-1] + ".lean")).read_text()
        bare = task["bare"]
        kind = None
        for k in ("prove", "disprove"):
            body = slot(text, "proof", f"{k}_{bare}")
            if body is not None and "sorry" not in body:
                kind = k
        if kind is None:
            continue
        imports = (slot(text, "imports") or "").strip()
        aux = (slot(text, "global_aux") or "") + "\n" + (slot(text, "proof_aux", f"{kind}_{bare}") or "")
        body = slot(text, "proof", f"{kind}_{bare}")
        jobs.append({"control": "positive", "task": task, "thm": f"{kind}_{bare}", "aux": aux, "body": body, "imports": imports})
        other = "disprove" if kind == "prove" else "prove"
        jobs.append({"control": "neg_wrong_kind", "task": task, "thm": f"{other}_{bare}", "aux": aux, "body": body})
        jobs.append({"control": "neg_trivial", "task": task, "thm": f"{kind}_{bare}", "aux": "", "body": "simp"})
        jobs.append({"control": "neg_taint", "task": task, "thm": f"{kind}_{bare}", "aux": "", "body": "exact sorry"})
# swapped proofs: each positive body moved to another spec in the same benchmark
pos = [j for j in jobs if j["control"] == "positive"]
random.seed(0)
for j in pos:
    peers = [p for p in pos if p["task"]["benchmark_id"] == j["task"]["benchmark_id"] and p is not j]
    if peers:
        p = random.choice(peers)
        jobs.append({"control": "neg_swapped", "task": j["task"], "thm": j["thm"], "aux": p["aux"], "body": p["body"]})

def run(j):
    t = j["task"]
    r = check(built / t["benchmark_id"], t["proof_file"], j["thm"], j["aux"], j["body"], t["trusted_axioms"],
              imports=j.get("imports") or "")
    return {"control": j["control"], "task_id": t["task_id"], "thm": j["thm"], "imports": bool(j.get("imports")), **r}

with ThreadPoolExecutor(48) as pool:
    results = list(pool.map(run, jobs))
out.write_text(json.dumps(results, indent=1))
from collections import Counter
for c in ["positive", "neg_wrong_kind", "neg_trivial", "neg_taint", "neg_swapped"]:
    print(c, dict(Counter(r["status"] for r in results if r["control"] == c)))
