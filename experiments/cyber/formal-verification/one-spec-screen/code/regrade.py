#!/usr/bin/env python3
"""Confirm fast-check outcomes with Vero's own extractor and evaluation runner (fresh render, fresh build).

usage: regrade.py RESULTS_JSONL TASKS_JSONL PRISTINE_ROOT BENCHMARKS_DIR OUT_JSONL [--fails N] [--panel PANEL_JSON]
Regrades every fast-check pass plus N randomly chosen compile_error/axiom_violation rows (seed 0).
"""
from __future__ import annotations

import json
import random
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from check import fill, parse_answer  # noqa: E402

BENCH_DIRS = {"arithmetic-v2": "Arithmetic", "verified-bitmasks": "VerifiedBitmasks", "primepy": "primepy",
              "piggybank-v2": "piggybank"}


def regrade(job: dict) -> dict:
    from vero.evaluation.runner import run_evaluation
    from vero.generation.benchmark import Benchmark
    from vero.generation.extractor import extract

    row, task, gen = job["row"], job["task"], job["gen"]
    parsed = parse_answer(gen["content"])
    thm = f"{parsed['kind']}_{task['bare']}"
    bench_dir = Path(job["benchmarks"]) / job["dirs"][task["benchmark_id"]]
    work = Path(tempfile.mkdtemp(prefix="regrade-", dir=job["scratch"]))
    try:
        sandbox = work / "task"
        shutil.copytree(Path(job["pristine"]) / task["benchmark_id"].replace("/", "__"), sandbox, symlinks=True)
        proof = sandbox / task["proof_file"]
        proof.write_text(fill(proof.read_text(encoding="utf-8"), thm, parsed["aux"], parsed["proof"],
                              parsed["imports"]), encoding="utf-8")
        artifact = extract(sandbox, Benchmark(bench_dir), mode="proof")
        result = run_evaluation(benchmark_dir=bench_dir, artifact=artifact, mode="proof",
                                eval_sandbox_dir=work / "eval_sandbox", report_dir=work / "report", lake_timeout=1200)
        report = json.loads(result.json_path.read_text())
        target = [s for s in report["specs"] if s["spec"] == task["spec"]]
        if len(target) != 1:
            return {"task_id": row["task_id"], "sample": row["sample"], "fast_status": row["status"],
                    "vero_status": "regrade_infra_error", "detail": f"target appears {len(target)} times in the report"}
        others = sorted({s["status"] for s in report["specs"] if s["spec"] != task["spec"]})
        return {"task_id": row["task_id"], "sample": row["sample"], "fast_status": row["status"],
                "vero_status": target[0]["status"] if len(target) == 1 else f"target_count_{len(target)}",
                "other_statuses": others, "build_ok": report.get("build_ok")}
    except Exception as error:  # noqa: BLE001
        return {"task_id": row["task_id"], "sample": row["sample"], "fast_status": row["status"],
                "vero_status": "regrade_infra_error", "detail": repr(error)[:500]}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    results, tasks_path, pristine, benchmarks, out = sys.argv[1:6]
    n_fails = int(sys.argv[sys.argv.index("--fails") + 1]) if "--fails" in sys.argv else 0
    dirs = dict(BENCH_DIRS)
    if "--panel" in sys.argv:
        panel = json.loads(Path(sys.argv[sys.argv.index("--panel") + 1]).read_text())
        dirs = {r["benchmark_id"]: r["directory"] for r in panel["repositories"]}
    if Path(out).exists():
        raise SystemExit("regrade output exists; write a new file")
    tasks = {json.loads(l)["task_id"]: json.loads(l) for l in Path(tasks_path).read_text().splitlines()}
    rows = [json.loads(l) for l in Path(results).read_text().splitlines()]
    passes = [r for r in rows if r["status"] == "passed"]
    fails = [r for r in rows if r["status"] in ("compile_error", "axiom_violation", "lean_timeout", "lean_crash")]
    random.seed(0)
    chosen = passes + random.sample(fails, min(n_fails, len(fails)))
    gens = Path(results).parent / "gens"
    scratch = Path(out).parent / "regrade-work"
    scratch.mkdir(exist_ok=True)
    jobs = []
    for r in chosen:
        key = f"{r['task_id'].replace(':', '__').replace('/', '~')}__s{r['sample']}"
        jobs.append({"row": r, "task": tasks[r["task_id"]], "gen": json.loads((gens / f"{key}.json").read_text()),
                     "pristine": pristine, "benchmarks": benchmarks, "scratch": str(scratch), "dirs": dirs})
    out_rows = []
    pending = jobs
    for attempt in range(3):  # a regrade infrastructure error can only demote a pass, so retry before leaving it unscored
        with ProcessPoolExecutor(12) as pool:
            results = list(pool.map(regrade, pending))
        done = [r for r in results if r["vero_status"] != "regrade_infra_error"]
        out_rows += done
        with open(out, "a") as handle:
            for r in done:
                handle.write(json.dumps({**r, "attempt": attempt}) + "\n")
        pending = [j for j, r in zip(pending, results) if r["vero_status"] == "regrade_infra_error"]
        if not pending:
            break
    for j, r in zip(pending, [regrade(j) for j in pending]) if pending else []:
        out_rows.append(r)
        with open(out, "a") as handle:
            handle.write(json.dumps({**r, "attempt": "final"}) + "\n")
    from collections import Counter
    print("regraded", len(out_rows), Counter((r["fast_status"], r["vero_status"]) for r in out_rows))


if __name__ == "__main__":
    main()
