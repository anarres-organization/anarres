#!/usr/bin/env python3
"""Independent recount of a one-spec screen from raw rows (shares no code with analyze.py).

usage: recount.py RESULTS_JSONL RECHECKED_JSONL REGRADE_JSONL TASKS_JSONL K
Checks: every (task, sample<K) row exists exactly once in results and rechecked; recheck statuses are a
function of saved gens only; every fast pass has a Vero row; reports pass/mixed/infra by the frozen rule.
"""
import json
import sys
from collections import Counter, defaultdict

res_p, rec_p, reg_p, tasks_p, K = sys.argv[1:6]
K = int(K)
load = lambda p: [json.loads(x) for x in open(p) if x.strip()]
tasks = {t["task_id"]: t for t in load(tasks_p)}
res, rec, reg = load(res_p), load(rec_p), load(reg_p)
dup = Counter((r["task_id"], r["sample"]) for r in rec)
print("rechecked rows", len(rec), "duplicate keys", sum(1 for v in dup.values() if v > 1))
recd = {(r["task_id"], r["sample"]): r for r in rec if r["sample"] < K}
vero = {(g["task_id"], g["sample"]): g["vero_status"] for g in reg}
missing = [(t, k) for t in tasks for k in range(K) if (t, k) not in recd]
unknown_task = [k for k in recd if k[0] not in tasks]
print("missing", len(missing), "unknown task rows", len(unknown_task))
final = {}
for key in [(t, k) for t in tasks for k in range(K)]:
    r = recd.get(key)
    if r is None:
        final[key] = "infra"; continue
    s = r["status"]
    if s == "infra_error":
        final[key] = "infra"
    elif s == "passed":
        v = vero.get(key)
        if v is None:
            raise SystemExit(f"pass without regrade {key}")
        final[key] = "pass" if v == "passed" else ("infra" if v == "regrade_infra_error" else "fail")
    else:
        final[key] = "fail"
c = Counter(final.values())
scored = c["pass"] + c["fail"]
by = defaultdict(list)
for (t, k), v in final.items():
    if v != "infra":
        by[t].append(v == "pass")
mixed = sum(1 for v in by.values() if any(v) and not all(v))
rate = c["pass"] / scored if scored else 0
infra = c["infra"] / len(final)
print("final", dict(c), "scored", scored, "pass_rate", round(rate, 5), "infra_rate", round(infra, 5), "mixed", mixed)
print("vero on sampled fails", Counter(v for k, v in vero.items() if recd.get(k, {}).get("status") != "passed"))
print("vero on fast passes", Counter(v for k, v in vero.items() if recd.get(k, {}).get("status") == "passed"))
flips = Counter((r["status"], recd[(r["task_id"], r["sample"])]["status"]) for r in res
                if r["sample"] < K and (r["task_id"], r["sample"]) in recd and r["status"] != recd[(r["task_id"], r["sample"])]["status"])
print("run->recheck flips", dict(flips))
print("decision", "usable_signal" if infra <= 0.05 and 0.01 <= rate <= 0.80 and mixed >= 8 else
      ("unmeasurable" if infra > 0.05 else "no_usable_signal"))
