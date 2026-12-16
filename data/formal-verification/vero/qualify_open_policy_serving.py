#!/usr/bin/env python3
"""Qualify an open-policy serving deployment before any Vero attempt.

The gate records six checks against a live loopback endpoint:

1. the local model directory matches the serving record's artifact digest
2. the engine's installed distributions match the record's installation digest,
   and the server process runs the record's exact command
3. the endpoint serves that directory under the record's name and context length
4. across several snapshots, every process on the declared GPUs belongs to the
   serving engine's own process tree, and no memory is held by an unlisted process
5. repeated fixture exchanges return a parsed ``sandbox_execute`` call whose
   multi-line Lean command arrives byte for byte, then accept the returned
   items and tool result on the next turn
6. single-stream decoding with a long input reaches the minimum rate over a
   full-length response.

It always writes one receipt and exits non-zero unless every check passes. It
never runs a Vero task.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import run_open_policy_probe as probe

CHARS_PER_TOKEN = 3.5
# Filler is sized above the target so the measured input reaches it.
FILLER_MARGIN = 1.2
UNATTRIBUTED_MEMORY_MIB = 2048
DISTRIBUTIONS_SCRIPT = (
    "import importlib.metadata as m\n"
    "names = sorted({f\"{d.metadata['Name'].lower()}=={d.version}\" for d in m.distributions()})\n"
    "print('\\n'.join(names))"
)
FIXTURE_COMMAND = (
    "cat > /tmp/Fixture.lean << 'EOF'\n"
    'theorem fixture (a b : Nat) (h : a < b) : a ≤ b ∧ "x" ≠ "y" := by\n'
    "  exact ⟨Nat.le_of_lt h, by decide⟩\n"
    "EOF\n"
    "echo done"
)
FIXTURE_SAMPLES = probe.GATE_MINIMUM_FIXTURE_SAMPLES
FILLER_LINE = (
    "theorem filler_{n} (a b : Nat) (h : a ≤ b) : a ≤ b + {n} := "
    "Nat.le_trans h (Nat.le_add_right b {n})\n"
)
FINAL_EVENTS = ("response.completed", "response.incomplete", "response.done")


def model_artifact_digest(model_dir: Path) -> str:
    """Digest every regular file under the model directory, ignoring hidden caches.

    Symbolic links are followed, so a snapshot directory of links hashes its blobs.
    """
    lines = []
    for path in sorted(p for p in model_dir.rglob("*") if p.is_file()):
        relative = path.relative_to(model_dir)
        if any(part.startswith(".") for part in relative.parts):
            continue
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 24), b""):
                digest.update(block)
        lines.append(f"{relative.as_posix()}\0{digest.hexdigest()}\n")
    return "sha256:" + hashlib.sha256("".join(lines).encode()).hexdigest()


def _run(command: list[str]) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=60).stdout


def installation_digest(python: str, run: Callable[[list[str]], str] = _run) -> dict:
    """Digest the sorted name==version list of every distribution the engine can import."""
    listing = run([python, "-I", "-c", DISTRIBUTIONS_SCRIPT])
    return {
        "digest": "sha256:" + hashlib.sha256(listing.encode()).hexdigest(),
        "distributions": listing.split(),
    }


def engine_check(record: dict, server_pid: int, run: Callable[[list[str]], str] = _run) -> dict:
    """Confirm the pinned installation and the exact server command line."""
    engine = record["engine"]
    installed = installation_digest(engine["python"], run)
    command = run(["ps", "-ww", "-o", "args=", "-p", str(server_pid)]).strip()
    expected_command = " ".join(record["launch"]["command"])
    version_line = f"{engine['name'].lower()}=={engine['version']}"
    checks = {
        "installation_digest": installed["digest"] == engine["installation_digest"],
        "engine_version": version_line in installed["distributions"],
        "command": command == expected_command,
    }
    return {
        "installation_digest": installed["digest"],
        "command": command,
        "checks": checks,
        "passed": all(checks.values()),
    }


def process_tree(root_pid: int, run: Callable[[list[str]], str] = _run) -> set[int]:
    children: dict[int, list[int]] = {}
    for line in run(["ps", "-e", "-o", "pid=,ppid="]).splitlines():
        fields = line.split()
        if len(fields) == 2:
            children.setdefault(int(fields[1]), []).append(int(fields[0]))
    tree, frontier = {root_pid}, [root_pid]
    while frontier:
        for child in children.get(frontier.pop(), []):
            if child not in tree:
                tree.add(child)
                frontier.append(child)
    return tree


def gpu_snapshot(gpu_indices: list[int], run: Callable[[list[str]], str]) -> dict:
    uuids, used = {}, {}
    for line in run(
        ["nvidia-smi", "--query-gpu=index,uuid,memory.used", "--format=csv,noheader,nounits"]
    ).splitlines():
        index, uuid, memory = (field.strip() for field in line.split(","))
        uuids[uuid] = int(index)
        used[int(index)] = int(memory)
    processes = []
    apps = run(
        [
            "nvidia-smi",
            "--query-compute-apps=gpu_uuid,pid,used_memory",
            "--format=csv,noheader,nounits",
        ]
    )
    for line in apps.splitlines():
        if not line.strip():
            continue
        uuid, pid, memory = (field.strip() for field in line.split(","))
        # A process on an unknown device (for example a MIG instance) is kept with no
        # index, so it can only make the check fail.
        index = uuids.get(uuid)
        if index is None or index in gpu_indices:
            processes.append({"gpu": index, "pid": int(pid), "memory_mib": int(memory)})
    # Memory that no listed process accounts for belongs to a process this host
    # cannot see, for example one inside another user's container.
    unattributed = {
        index: used[index] - sum(p["memory_mib"] for p in processes if p["gpu"] == index)
        for index in gpu_indices
        if index in used
    }
    return {"processes": processes, "unattributed_mib": unattributed}


def gpu_exclusivity(
    gpu_indices: list[int],
    server_pid: int,
    run: Callable[[list[str]], str] = _run,
    snapshots: int = 3,
    interval_seconds: float = 10.0,
) -> dict:
    """Pass when every snapshot shows only the server's processes, on every declared GPU."""
    tree = process_tree(server_pid, run)
    observed, passed = [], True
    for index in range(snapshots):
        if index:
            time.sleep(interval_seconds)
        snapshot = gpu_snapshot(gpu_indices, run)
        processes = snapshot["processes"]
        foreign = [p for p in processes if p["pid"] not in tree or p["gpu"] is None]
        served = {p["gpu"] for p in processes if p["pid"] in tree}
        hidden = {
            index: mib
            for index, mib in snapshot["unattributed_mib"].items()
            if mib > UNATTRIBUTED_MEMORY_MIB
        }
        ok = not foreign and not hidden and served == set(gpu_indices)
        passed = passed and ok
        observed.append({**snapshot, "foreign": foreign, "hidden_mib": hidden, "passed": ok})
    return {"gpus": gpu_indices, "server_pid": server_pid, "snapshots": observed, "passed": passed}


def served_model(record: dict, model_dir: Path, timeout: float = 60.0) -> dict:
    """Confirm the endpoint serves this directory under the record's name and length."""
    with urllib.request.urlopen(f"{record['endpoint']['api_base']}/models", timeout=timeout) as r:
        models = json.loads(r.read()).get("data") or []
    entry = next((m for m in models if m.get("id") == record["served_model_name"]), None)
    if entry is None:
        return {"passed": False, "error": "served_model_name is not listed", "listed": models}
    root = entry.get("root")
    max_model_len = entry.get("max_model_len")
    same_dir = root is not None and Path(root).resolve() == model_dir.resolve()
    same_len = max_model_len == record["launch"]["max_model_len"]
    return {
        "root": root,
        "max_model_len": max_model_len,
        "passed": bool(same_dir and same_len),
    }


def _fixture_once(respond: Callable[..., dict], timeout: float) -> dict:
    items: list[dict[str, Any]] = [
        {
            "role": "developer",
            "content": "You are a Lean 4 proof engineer working in a sandbox. Use the tools.",
        },
        {
            "role": "user",
            "content": "Call the sandbox_execute tool exactly once. Its command argument must be "
            "the text between the BEGIN and END lines, byte for byte.\nBEGIN\n"
            + FIXTURE_COMMAND
            + "\nEND",
        },
    ]
    try:
        first = respond(items, api_key="local", timeout=timeout)
    except Exception as exc:
        return {"passed": False, "error": f"first turn: {type(exc).__name__}: {exc}"}
    calls = [item for item in first["output"] if item.get("type") == "function_call"]
    if len(calls) != 1 or calls[0].get("name") != "sandbox_execute":
        return {"passed": False, "error": "expected one parsed sandbox_execute call"}
    try:
        arguments = json.loads(calls[0].get("arguments") or "{}")
    except ValueError:
        return {"passed": False, "error": "tool-call arguments are not JSON"}
    if not isinstance(arguments, dict) or arguments.get("command") != FIXTURE_COMMAND:
        return {"passed": False, "error": "command did not arrive byte for byte"}
    items.extend(first["output"])
    items.append({"type": "function_call_output", "call_id": calls[0]["call_id"], "output": "done"})
    try:
        respond(items, api_key="local", timeout=timeout)
    except Exception as exc:
        return {"passed": False, "error": f"second turn: {type(exc).__name__}: {exc}"}
    return {"passed": True}


def fixture_exchange(
    respond: Callable[..., dict], samples: int = FIXTURE_SAMPLES, timeout: float = 600.0
) -> dict:
    """Every sample must pass, so a parser that drops characters cannot pass by luck."""
    results = [_fixture_once(respond, timeout) for _ in range(samples)]
    return {"samples": results, "passed": all(r["passed"] for r in results)}


def filler_text(target_tokens: int) -> str:
    lines, total, n = [], 0, 0
    while total < target_tokens * CHARS_PER_TOKEN:
        line = FILLER_LINE.format(n=n)
        lines.append(line)
        total += len(line)
        n += 1
    return "".join(lines)


def stream_decode_rate(
    record: dict, target_input_tokens: int, output_tokens: int, timeout: float = 1800.0
) -> dict:
    """Measure output tokens per second after the first streamed delta."""
    payload = probe.build_payload(
        [
            {"role": "developer", "content": "You are a Lean 4 proof engineer."},
            {
                "role": "user",
                "content": filler_text(int(target_input_tokens * FILLER_MARGIN))
                + "\n\nList Lean 4 tactics, one per line with a short description, "
                "and keep going until you are stopped.",
            },
        ],
        record,
        tools=[],
        max_tokens=output_tokens,
    )
    payload["stream"] = True
    request = urllib.request.Request(
        f"{record['endpoint']['api_base']}/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    start = time.monotonic()
    first_delta = None
    usage: dict[str, Any] = {}
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            event = json.loads(data)
            kind = event.get("type", "")
            if kind.endswith(".delta") and first_delta is None:
                first_delta = time.monotonic()
            if kind in FINAL_EVENTS:
                usage = (event.get("response") or {}).get("usage") or {}
    end = time.monotonic()
    produced = int(usage.get("output_tokens", 0))
    decode_seconds = (end - first_delta) if first_delta is not None else None
    rate = produced / decode_seconds if decode_seconds else 0.0
    return {
        "input_tokens": int(usage.get("input_tokens", 0)),
        "output_tokens": produced,
        "requested_output_tokens": output_tokens,
        "time_to_first_delta_seconds": round(first_delta - start, 3) if first_delta else None,
        "decode_seconds": round(decode_seconds, 3) if decode_seconds else None,
        "tokens_per_second": round(rate, 2),
    }


def decode_gate(
    record: dict, target_input_tokens: int, output_tokens: int, minimum_rate: float
) -> dict:
    try:
        measured = stream_decode_rate(record, target_input_tokens, output_tokens)
    except Exception as exc:
        return {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
    measured["passed"] = (
        measured["input_tokens"] >= target_input_tokens
        and measured["output_tokens"] >= 0.9 * output_tokens
        and measured["tokens_per_second"] >= minimum_rate
    )
    measured.update(target_input_tokens=target_input_tokens, minimum_tokens_per_second=minimum_rate)
    return measured


def guarded(check: Callable[[], dict]) -> dict:
    try:
        return check()
    except Exception as exc:
        return {"passed": False, "error": f"{type(exc).__name__}: {exc}"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--harness", type=Path, required=True)
    parser.add_argument("--serving-record", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--server-pid", type=int, required=True)
    parser.add_argument("--gpu", type=int, action="append", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--target-input-tokens", type=int, default=probe.GATE_MINIMUM_INPUT_TOKENS)
    parser.add_argument("--decode-output-tokens", type=int, default=8192)
    parser.add_argument(
        "--minimum-tokens-per-second", type=float, default=probe.GATE_MINIMUM_TOKENS_PER_SECOND
    )
    args = parser.parse_args()
    if args.receipt.exists():
        raise SystemExit("--receipt must not exist")

    harness = probe.load_harness(args.harness.resolve())
    record = probe.validate_serving_record(
        json.loads(args.serving_record.read_text(encoding="utf-8"))
    )
    model_dir = args.model_dir.resolve()

    def artifact() -> dict:
        computed = model_artifact_digest(model_dir)
        recorded = record["model"]["artifact_sha256"]
        return {"computed": computed, "recorded": recorded, "passed": computed == recorded}

    checks = {
        "artifact": guarded(artifact),
        "engine": guarded(lambda: engine_check(record, args.server_pid)),
        "served_model": guarded(lambda: served_model(record, model_dir)),
        "gpu_exclusivity": guarded(lambda: gpu_exclusivity(sorted(set(args.gpu)), args.server_pid)),
        "fixture_exchange": guarded(
            lambda: fixture_exchange(probe.make_responder(harness, record))
        ),
        "decode_rate": decode_gate(
            record,
            args.target_input_tokens,
            args.decode_output_tokens,
            args.minimum_tokens_per_second,
        ),
    }
    receipt = {
        "schema_version": probe.RECEIPT_SCHEMA,
        "serving_record_digest": probe.canonical_digest(record),
        "harness_sha256": f"sha256:{probe.PINNED_HARNESS_SHA256}",
        "wrapper_version": probe.WRAPPER_VERSION,
        "deployment": {"server_pid": args.server_pid, "gpus": sorted(set(args.gpu))},
        "checks": checks,
        "qualified": all(check["passed"] for check in checks.values()),
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"qualified": receipt["qualified"], "receipt": str(args.receipt)}))
    if not receipt["qualified"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
