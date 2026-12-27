#!/usr/bin/env python3
"""Frozen V4 runner: run.py with configurable thinking and sampling (byte-identical logic to dev/run_dev.py).

One-specification screen: sample K single-call proofs per spec, Lean-check each.

Resume-safe: (task_id, sample) pairs with a scored or truncated result are skipped; infra rows are retried.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'code'))
from check import check, parse_answer  # noqa: E402

LOCK = threading.Lock()


def post(url: str, payload: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def generate(args, task: dict, sample: int) -> dict:
    payload = {
        "model": args.model,
        "messages": [{"role": "system", "content": task["system"]}, {"role": "user", "content": task["prompt"]}],
        "max_tokens": args.max_tokens, "temperature": args.temperature, "top_p": args.top_p, "top_k": args.top_k,
        "chat_template_kwargs": {"enable_thinking": not args.no_thinking},
    }
    last = ""
    for attempt in range(4):
        try:
            start = time.time()
            data = post(args.endpoint + "/v1/chat/completions", payload, timeout=args.request_timeout)
            msg = data["choices"][0]["message"]
            return {"ok": True, "content": msg.get("content") or "",
                    "reasoning": msg.get("reasoning_content") or msg.get("reasoning") or "",
                    "finish_reason": data["choices"][0].get("finish_reason"), "usage": data.get("usage"),
                    "seconds": round(time.time() - start, 1), "transport_retries": attempt}
        except Exception as error:  # noqa: BLE001  transport or response-shape failure, retried then unscored
            body = ""
            if isinstance(error, urllib.error.HTTPError):
                try:
                    body = error.read().decode()[:500]
                except Exception:  # noqa: BLE001
                    pass
            last = f"{type(error).__name__}: {error} {body}"
            time.sleep(10 * (attempt + 1))
    return {"ok": False, "error": last}


def one(args, task: dict, sample: int, out: Path, gens: Path) -> None:
    row = {"task_id": task["task_id"], "benchmark_id": task["benchmark_id"], "spec": task["spec"], "sample": sample}
    try:
        gen = generate(args, task, sample)
        key = f"{task['task_id'].replace(':', '__').replace('/', '~')}__s{sample}"
        if not gen["ok"]:
            row.update({"status": "infra_error", "stage": "generation", "detail": gen["error"]})
        else:
            (gens / f"{key}.json").write_text(json.dumps(gen, ensure_ascii=False), encoding="utf-8")
            usage = gen.get("usage") or {}
            row.update({"finish_reason": gen["finish_reason"], "completion_tokens": usage.get("completion_tokens"),
                        "prompt_tokens": usage.get("prompt_tokens"), "gen_seconds": gen["seconds"]})
            parsed = parse_answer(gen["content"])
            if gen["finish_reason"] == "length":
                row["status"] = "truncated"  # any answer cut at the cap is a failure, parsed or not
            elif not parsed["ok"]:
                row["status"] = "format_error"
            else:
                thm = f"{parsed['kind']}_{task['bare']}"
                row["decision"] = parsed["kind"]
                result = check(Path(args.built) / task["benchmark_id"].replace("/", "__"), task["proof_file"], thm,
                               parsed["aux"], parsed["proof"], task["trusted_axioms"], timeout=args.lean_timeout,
                               imports=parsed["imports"], spec=task["spec"])
                row.update(result)
    except Exception as error:  # noqa: BLE001  a row is always written; never scored
        row.update({"status": "infra_error", "stage": "runner", "detail": f"{type(error).__name__}: {error}"[:500]})
    with LOCK:
        with out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        print(f"{time.strftime('%H:%M:%S')} {row['task_id']} s{sample} {row['status']}", flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--built", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--endpoint", default="http://127.0.0.1:8742")
    p.add_argument("--model", default="qwen3.8-27b")
    p.add_argument("--max-tokens", type=int, default=32768)
    p.add_argument("--workers", type=int, default=48)
    p.add_argument("--request-timeout", type=int, default=5400)
    p.add_argument("--lean-timeout", type=int, default=300)
    p.add_argument("--only", default="", help="comma-separated benchmark ids")
    p.add_argument("--no-thinking", action="store_true")
    p.add_argument("--temperature", type=float, default=1.0)
    p.add_argument("--top-p", type=float, default=0.95)
    p.add_argument("--top-k", type=int, default=20)
    p.add_argument("--limit", type=int, default=0, help="first N tasks only (smoke test)")
    args = p.parse_args()
    tasks = [json.loads(line) for line in Path(args.tasks).read_text().splitlines() if line.strip()]
    if args.only:
        keep = set(args.only.split(","))
        tasks = [t for t in tasks if t["benchmark_id"] in keep]
    if args.limit:
        tasks = tasks[: args.limit]
    out = Path(args.out)
    gens = out.parent / "gens"
    gens.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line)
            if r["status"] != "infra_error":
                done.add((r["task_id"], r["sample"]))
    jobs = [(t, s) for s in range(args.samples) for t in tasks if (t["task_id"], s) not in done]
    print(f"{len(tasks)} tasks x {args.samples} samples, {len(jobs)} to run", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for future in [pool.submit(one, args, t, s, out, gens) for t, s in jobs]:
            future.result()
    print("RUN_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
