#!/usr/bin/env python3
"""Freeze the thinking-off pool screen (V4) before any of its outcomes exist.

usage: freeze_v4.py PERSPEC_DIR OUT_PROTOCOL_JSON
Derived from the frozen V3 protocol. Only sampling, runner and launcher change, and every one of
those settings is the one the development arm (four lifecycle repositories) used unchanged.
Refuses to overwrite and refuses to run once V4 outcomes exist.
"""
import hashlib
import json
import sys
import time
from pathlib import Path


def sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


P = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
if out.exists():
    raise SystemExit("protocol exists; frozen protocols are never rewritten")
if (P / "v4" / "results.jsonl").exists():
    raise SystemExit("V4 outcomes already exist; cannot freeze after the fact")
v3_path = P / "one-spec-screen-v3.protocol.json"
v3 = json.loads(v3_path.read_text())
assert sha(v3_path) == "sha256:bdf0bcfbb2f400bcb78ff1ac60803b49504aa56a7dd4622139d46339d0ba951c", "v3 protocol changed"
assert v3["tasks"]["file_sha256"] == sha(P / "pool-tasks.jsonl"), "pool tasks changed since v3"
for name, digest in v3["code"].items():
    if name != "run.py":
        assert sha(P / "code" / name) == digest, f"{name} changed since v3"
longest = max(len(json.loads(l)["prompt"]) for l in open(P / "pool-tasks.jsonl"))
assert longest / 2.5 < 131072 - 16384, f"prompt may exceed the context window: {longest} chars"
dev = json.loads((P / "dev" / "nothink" / "analysis.json").read_text())
p = dict(v3)
p["schema_version"] = "anarres.formal-verification-one-spec-screen.v2"
p["frozen_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
p["status"] = "frozen_before_outcomes"
p.pop("supersedes", None)
p["companion_of"] = {
    "protocol": "one-spec-screen-v3.protocol.json",
    "sha256": sha(v3_path),
    "relation": "same tasks, checker, grader, scoring and decision rule; only the operating point differs "
                "(thinking off, shorter cap). V3 (thinking on) is paused, not withdrawn; neither screen's "
                "outcome is used to change the other.",
}
p["question"] = ("Does Qwen3.8-27B with thinking off, given one Vero specification per call, show usable signal "
                 "on development repositories that no Anarres probe has measured?")
p["sampling"] = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "enable_thinking": False, "max_tokens": 16384,
                 "samples_per_specification": 4, "seed": "unset (independent draws)"}
p["serving"] = dict(v3["serving"])
p["serving"]["note"] = "the V3 server process (same driver and settings) is shared; the V3 client is paused"
code = dict(v3["code"])
code.pop("run.py")
code["run_v4.py"] = sha(P / "code" / "run_v4.py")
p["code"] = code
p["launcher_sha256"] = sha(P / "code" / "start_v4.sh")
p["check_concurrency"] = 24
p["scoring"] = dict(v3["scoring"])
p["scoring"]["infra_rate"] = "all unscored rows over the expected 2,764 rows"
p["operating_point_evidence"] = {
    "source": "development arm on the four lifecycle repositories (347 specifications, 2 samples each), "
              "run before this freeze; no pool outcome with thinking off existed",
    "dev_analysis_sha256": sha(P / "dev" / "nothink" / "analysis.json"),
    "dev_pass_rate": round(dev["overall"]["pass_rate"], 4),
    "dev_vero_confirmed_passes": dev["vero_confirmed_passes"],
    "dev_mixed_groups": dev["overall"]["mixed_groups"],
    "dev_generated_tokens": dev["overall"]["generated_tokens"],
    "matched_thinking_on_comparison": "on the 92 arithmetic-v2 calls both arms ran: thinking on 23 passes in "
                                      "2,290,334 tokens, thinking off 17 passes in 223,978 tokens",
}
p["relation_to_v1"] = ("V1 and the thinking-off development arm are exploratory and ran only on the four lifecycle "
                       "repositories, which this screen does not use.")
p["analysis_command"] = "analyze.py v4/rechecked.jsonl pool-tasks.jsonl --regrade v4/regrade.jsonl --samples 4"
out.write_text(json.dumps(p, indent=1, ensure_ascii=False) + "\n")
print(sha(out))
