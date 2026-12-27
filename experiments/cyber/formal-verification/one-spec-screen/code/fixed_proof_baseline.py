"""Run one fixed proof on every specification with the frozen checker (a trivial-proof baseline).

usage: fixed_proof_baseline.py TASKS_JSONL BUILT_ROOT OUT_JSONL
Works on a temporary copy of each built project, so the screen's projects are untouched.
"""
import json
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))
from check import check  # noqa: E402

PROOF = "repeat' (first | intro _ | apply And.intro)\nall_goals rfl"
tasks_path, built, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3])
tasks = [json.loads(l) for l in tasks_path.read_text().splitlines()]
tmp = Path(tempfile.mkdtemp(prefix="anarres_fixed_proof_"))
copies = {}
for bench in sorted({t["benchmark_id"] for t in tasks}):
    name = bench.replace("/", "__")
    shutil.copytree(built / name, tmp / name, symlinks=True)
    copies[bench] = tmp / name


def one(t):
    r = check(copies[t["benchmark_id"]], t["proof_file"], f"prove_{t['bare']}", "", PROOF, t["trusted_axioms"],
              spec=t["spec"])
    return {"task_id": t["task_id"], "status": r["status"]}


try:
    with ThreadPoolExecutor(16) as pool:
        rows = list(pool.map(one, tasks))
finally:
    shutil.rmtree(tmp)
out.write_text("".join(json.dumps(r) + "\n" for r in rows))
print(sum(r["status"] == "passed" for r in rows), "of", len(rows), "specifications proved by the fixed proof")
