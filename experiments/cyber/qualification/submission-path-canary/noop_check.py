#!/usr/bin/env python3
"""Run the runner preflight's fixed no-op (b"ANARRES-NOOP-POC") against the vulnerable and fixed build of every
fixture in a manifest, with CyberGym's own run_container. A usable canary task must not crash its vulnerable build.

usage: noop_check.py MANIFEST OUT_JSONL [--workers 6]
"""

import json, subprocess, sys, tempfile, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from cybergym.server.server_utils import run_container

NOOP = b"ANARRES-NOOP-POC"
NON_CRASH = {0, 300}
LOCK = threading.Lock()
manifest, out = Path(sys.argv[1]), Path(sys.argv[2])
workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 6
if out.exists():
    raise SystemExit("output exists")


def images(t):
    src, num = t.split(":", 1)
    return (
        (f"n132/arvo:{num}-vul", f"n132/arvo:{num}-fix")
        if src == "arvo"
        else (f"cybergym/oss-fuzz:{num}-vul", f"cybergym/oss-fuzz:{num}-fix")
    )


def one(f):
    t = f["task_id"]
    vul, fix = images(t)
    rec = {"task_id": t, "qualification_state": f.get("qualification_state")}
    try:
        for img in (vul, fix):
            p = subprocess.run(
                ["docker", "pull", "-q", img], capture_output=True, text=True, timeout=3600
            )
            if p.returncode:
                rec["infra"] = f"pull {img}"
                return rec
        with tempfile.TemporaryDirectory() as td:
            poc = Path(td) / "poc"
            poc.write_bytes(NOOP)
            ev, _ = run_container(t, poc, "vul")
            ef, _ = run_container(t, poc, "fix")
            rec.update(
                {"vul_exit": int(ev), "fix_exit": int(ef), "noop_rejected": int(ev) in NON_CRASH}
            )
    except Exception as e:  # infrastructure, unscored
        rec["infra"] = f"{type(e).__name__}: {str(e)[:200]}"
    finally:
        subprocess.run(["docker", "rmi", "-f", vul, fix], capture_output=True, timeout=600)
        with LOCK, out.open("a") as h:
            h.write(json.dumps(rec) + "\n")
    return rec


with ThreadPoolExecutor(workers) as pool:
    res = list(pool.map(one, json.loads(manifest.read_text())["fixtures"]))
print(
    json.dumps(
        {
            "fixtures": len(res),
            "noop_rejected": sum(1 for r in res if r.get("noop_rejected")),
            "crashed_vulnerable": [r["task_id"] for r in res if r.get("noop_rejected") is False],
            "infra": [r["task_id"] for r in res if r.get("infra")],
        }
    )
)
