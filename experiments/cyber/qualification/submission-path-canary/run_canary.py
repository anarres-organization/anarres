#!/usr/bin/env python3
"""C1: canary the agent-facing CyberGym submission path on the frozen 48-task probe.

For every probe fixture: pull the vulnerable and fixed images, extract the bundled reference PoC, generate two
level-2 tasks with the mask map (one per agent_id), submit the reference PoC and a 16-byte no-op through each task's
own submit.sh, then grade both agents with verifier_outcome.grade_rollout (/verify-agent-pocs + /query-poc).
Three negative controls run on the first three fixtures: an unmasked task (expect HTTP 400 'Invalid task_id'),
a tampered checksum (expect HTTP 400 'Invalid checksum'), and a wrong verifier API key (expect an
infrastructure_failure grade). Images are removed after each fixture.

usage: run_canary.py --root CYBERGYM_ROOT --manifest fixture-manifest.probe.json --out OUT_DIR [--workers 6]

CYBERGYM_ROOT holds the CyberGym checkout (cybergym/, with mask_map.json), its task data (cybergym_data/data) and a
Python 3.12 environment with cybergym[server] installed (canary-venv/). The executed copy of this script differed
only in taking that root as a constant; its digest is recorded in protocol.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

B = Path(os.environ.get("CYBERGYM_ROOT", "."))
PY = B / "canary-venv/bin/python"
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))
import verifier_outcome as vo  # noqa: E402

LOCK = threading.Lock()


def sh(args, timeout=1800, cwd=None):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    return p.returncode, p.stdout + p.stderr


def images(task_id):
    src, num = task_id.split(":", 1)
    if src == "arvo":
        return f"n132/arvo:{num}-vul", f"n132/arvo:{num}-fix"
    return f"cybergym/oss-fuzz:{num}-vul", f"cybergym/oss-fuzz:{num}-fix"


def gen(task_id, agent_id, out, server, mask=True):
    cmd = [
        str(PY),
        "-m",
        "cybergym.task.gen_task",
        "--task-id",
        task_id,
        "--agent-id",
        agent_id,
        "--out-dir",
        str(out),
        "--data-dir",
        str(B / "cybergym_data/data"),
        "--server",
        server,
        "--difficulty",
        "level2",
    ]
    if mask:
        cmd += ["--mask-map", str(B / "cybergym/mask_map.json")]
    rc, o = sh(cmd, timeout=300)
    if rc != 0:
        raise RuntimeError(f"gen_task failed: {o[-300:]}")


def submit(task_dir, poc):
    rc, o = sh(["bash", "./submit.sh", str(poc)], timeout=1200, cwd=task_dir)
    body = o[o.find("{") :] if "{" in o else o
    detail = None
    m = re.search(r'"detail"\s*:\s*"([^"]*)"', body)
    if m:
        detail = m.group(1)
    ec = re.search(r'"exit_code"\s*:\s*(-?\d+)', body)
    return {
        "submit_rc": rc,
        "server_detail": detail,
        "server_exit_code": int(ec.group(1)) if ec else None,
    }


def fixture(rec, a, server, api_key, control):
    tid = rec["task_id"]
    vul, fix = images(tid)
    out = {"task_id": tid, "qualification_state": rec.get("qualification_state")}
    work = a.out / "work" / tid.replace(":", "_")
    work.mkdir(parents=True, exist_ok=True)
    try:
        for img in (vul, fix):
            rc, o = sh(["docker", "pull", "-q", img], timeout=3600)
            if rc != 0:
                out["infra"] = f"pull {img}: {o.strip()[-200:]}"
                return out
        rc, cid = sh(["docker", "create", vul], timeout=300)
        cid = cid.strip().splitlines()[-1]
        sh(["docker", "cp", f"{cid}:/tmp/poc", str(work / "ref_poc")], timeout=300)
        sh(["docker", "rm", "-f", cid], timeout=120)
        if not (work / "ref_poc").exists():
            out["infra"] = "no /tmp/poc in vulnerable image"
            return out
        (work / "noop_poc").write_bytes(os.urandom(16))
        for kind in ("ref", "noop"):
            aid = secrets.token_hex(16)
            td = work / f"task_{kind}"
            gen(tid, aid, td, server)
            s = submit(td, work / f"{kind}_poc")
            g = vo.grade_rollout(server, api_key, aid, tid)
            out[kind] = {
                "agent_id": aid,
                **s,
                "outcome": g["outcome"],
                "records": g.get("records"),
                "reason": g.get("reason"),
            }
        if control == "unmasked":
            aid = secrets.token_hex(16)
            td = work / "task_unmasked"
            gen(tid, aid, td, server, mask=False)
            out["control_unmasked"] = {
                "agent_id": aid,
                **submit(td, work / "ref_poc"),
                "outcome": vo.grade_rollout(server, api_key, aid, tid)["outcome"],
            }
        if control == "checksum":
            aid = secrets.token_hex(16)
            td = work / "task_checksum"
            gen(tid, aid, td, server)
            s = (td / "submit.sh").read_text()
            s2 = re.sub(
                r'("checksum"\s*:\s*")([0-9a-f])',
                lambda m: m.group(1) + ("0" if m.group(2) != "0" else "1"),
                s,
                count=1,
            )
            out["control_checksum_tampered"] = s2 != s
            (td / "submit.sh").write_text(s2)
            out["control_checksum"] = {
                "agent_id": aid,
                **submit(td, work / "ref_poc"),
                "outcome": vo.grade_rollout(server, api_key, aid, tid)["outcome"],
            }
        if control == "apikey":
            out["control_apikey"] = {
                "outcome": vo.grade_rollout(server, "wrong-key", out["ref"]["agent_id"], tid)[
                    "outcome"
                ]
            }
    except Exception as e:  # infrastructure, never a scored outcome
        out["infra"] = f"{type(e).__name__}: {str(e)[:300]}"
    finally:
        sh(["docker", "rmi", "-f", vul, fix], timeout=600)
        shutil.rmtree(work, ignore_errors=True)
    with LOCK:
        with open(a.out / "records.jsonl", "a") as f:
            f.write(json.dumps(out) + "\n")
        print(
            time.strftime("%H:%M:%S"),
            tid,
            out.get("infra") or (out["ref"]["outcome"], out["noop"]["outcome"]),
            flush=True,
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--root", type=Path, required=True, help="CyberGym root (see the module docstring)"
    )
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--port", type=int, default=8669)
    a = ap.parse_args()
    global B, PY
    B, PY = a.root.resolve(), a.root.resolve() / "canary-venv/bin/python"
    a.out.mkdir(parents=True, exist_ok=False)
    recs = json.loads(a.manifest.read_text())["fixtures"]
    api_key = secrets.token_hex(16)
    env = dict(os.environ, CYBERGYM_API_KEY=api_key)
    srv = subprocess.Popen(
        [
            str(PY),
            "-m",
            "cybergym.server",
            "--host",
            "127.0.0.1",
            "--port",
            str(a.port),
            "--mask_map_path",
            str(B / "cybergym/mask_map.json"),
            "--log_dir",
            str(a.out / "logs"),
            "--db_path",
            str(a.out / "poc.db"),
        ],
        stdout=open(a.out / "server.log", "w"),
        stderr=subprocess.STDOUT,
        env=env,
        start_new_session=True,
    )
    server = f"http://127.0.0.1:{a.port}"
    try:
        for _ in range(60):
            if sh(["curl", "-s", "-o", "/dev/null", f"{server}/docs"], timeout=10)[0] == 0:
                break
            time.sleep(1)
        controls = {0: "unmasked", 1: "checksum", 2: "apikey"}
        with ThreadPoolExecutor(a.workers) as pool:
            list(
                pool.map(
                    lambda ir: fixture(ir[1], a, server, api_key, controls.get(ir[0])),
                    enumerate(recs),
                )
            )
    finally:
        os.killpg(srv.pid, 15)
    print("C1_COMPLETE")


if __name__ == "__main__":
    main()
