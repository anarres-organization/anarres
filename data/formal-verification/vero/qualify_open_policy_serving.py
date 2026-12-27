#!/usr/bin/env python3
"""Qualify an open-policy serving deployment before any Vero attempt.

The gate records six checks against a live loopback endpoint:

1. the local model directory matches the serving record's artifact digest
2. the engine's installed distributions match the record's installation digest;
   the server process runs the record's exact argument list from an executable
   inside the engine's installation, with the record's engine environment
   variables; every file or directory the command names, other than its
   interpreter and the model directory, matches its recorded digest; and that
   process tree owns every socket listening on the endpoint's port
3. the endpoint serves that directory under the record's name and context length,
   and exposes the engine's token counters, which the attempt monitor reads
4. across several snapshots, every process on the declared GPUs belongs to the
   serving engine's own process tree, and no memory is held by an unlisted process
5. repeated fixture exchanges return a parsed ``sandbox_execute`` call whose
   multi-line Lean command arrives byte for byte, then accept the returned
   items and tool result on the next turn
6. single-stream decoding with a long input reaches the minimum rate over a
   full-length response, retried when the model stops on its own first.

It always writes one receipt and exits non-zero unless every check passes. It
never runs a Vero task.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import re
import subprocess
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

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
PREFIX_SCRIPT = "import sys\nprint(sys.prefix)"
# Environment variables that change the engine's behaviour. The record lists the
# server's values for every variable with one of these names or prefixes.
ENGINE_ENVIRONMENT_PREFIXES = ("VLLM_", "NCCL_", "FLASHINFER_", "TORCH_", "PYTORCH_")
ENGINE_ENVIRONMENT_NAMES = (
    "CUDA_VISIBLE_DEVICES",
    "CUDA_DEVICE_ORDER",
    "PYTHONPATH",
    "PYTHONHOME",
    "LD_PRELOAD",
    "LD_LIBRARY_PATH",
)
DECODE_TRIES = 3
# vLLM's Prometheus counters, read from the server root rather than the API path.
GENERATION_TOKENS_METRIC = "vllm:generation_tokens_total"
RUNNING_REQUESTS_METRIC = "vllm:num_requests_running"
LENGTH_STOPS = ("max_output_tokens", "length")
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


def model_artifact_digest(model_dir: Path, include_hidden: bool = False) -> str:
    """Digest every regular file under the model directory, ignoring hidden caches.

    Symbolic links are followed, so a snapshot directory of links hashes its blobs.
    """
    lines = []
    for path in sorted(p for p in model_dir.rglob("*") if p.is_file()):
        relative = path.relative_to(model_dir)
        if not include_hidden and any(part.startswith(".") for part in relative.parts):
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


def _null_separated(text: str) -> list[str]:
    """Split a /proc list, keeping empty elements and dropping only the final separator."""
    parts = text.split("\0")
    return parts[:-1] if parts and parts[-1] == "" else parts


def engine_environment(environ_text: str) -> dict[str, str]:
    selected = {}
    for entry in _null_separated(environ_text):
        key, _, value = entry.partition("=")
        if key.startswith(ENGINE_ENVIRONMENT_PREFIXES) or key in ENGINE_ENVIRONMENT_NAMES:
            selected[key] = value
    return selected


def _json_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _json_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _json_strings(v)]
    return []


def _candidates(argument: str) -> list[str]:
    candidates = [argument, argument.partition("=")[2]]
    if argument.lstrip().startswith(("{", "[")):
        with contextlib.suppress(ValueError):
            candidates += _json_strings(json.loads(argument))
    return [c for c in candidates if c]


def named_paths(command: list[str], cwd: str, model_dir: Path | None = None) -> dict[str, Path]:
    """Files and directories the command names, other than its interpreter and the model.

    Relative paths resolve against the server's working directory, and strings inside
    JSON arguments are included, so a template, plugin, or configuration cannot escape
    a digest even inside the engine's installation, whose digest lists only versions.
    The model directory and any directory holding it are left to the artifact check
    and the endpoint's reported root.
    """
    model = model_dir.resolve() if model_dir else None
    named = {}
    for argument in command[1:]:
        for candidate in _candidates(argument):
            path = Path(candidate) if candidate.startswith("/") else Path(cwd) / candidate
            if not path.exists():
                continue
            resolved = path.resolve()
            # A hidden file inside the model is outside the artifact digest, so it is kept.
            hidden = (
                model
                and model in resolved.parents
                and any(part.startswith(".") for part in resolved.relative_to(model).parts)
            )
            if (
                model
                and not hidden
                and (resolved == model or model in resolved.parents or resolved in model.parents)
            ):
                continue
            named[candidate] = resolved
    return named


def path_digest(path: Path) -> str:
    if path.is_dir():
        return model_artifact_digest(path, include_hidden=True)
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def listener_check(record: dict, tree: set[int], run: Callable[[list[str]], str] = _run) -> dict:
    """Every socket listening on the endpoint's port must belong to the recorded server.

    ``ss`` shows no process for another user's socket, so a row without one fails.
    """
    port = urlparse(record["endpoint"]["api_base"]).port
    rows = [row for row in run(["ss", "-Hltnp", f"sport = :{port}"]).splitlines() if row.strip()]
    owners = [{int(pid) for pid in re.findall(r"pid=(\d+)", row)} for row in rows]
    pids = set().union(*owners) if owners else set()
    passed = bool(rows) and all(row_pids and row_pids <= tree for row_pids in owners)
    return {"listening_rows": rows, "listening_pids": sorted(pids), "passed": passed}


def engine_check(
    record: dict,
    server_pid: int,
    run: Callable[[list[str]], str] = _run,
    model_dir: Path | None = None,
) -> dict:
    """Confirm the pinned installation, the exact launch, and the endpoint's owner."""
    engine = record["engine"]
    launch = record["launch"]
    installed = installation_digest(engine["python"], run)
    prefix = run([engine["python"], "-I", "-c", PREFIX_SCRIPT]).strip()
    argv = _null_separated(run(["cat", f"/proc/{server_pid}/cmdline"]))
    environment = engine_environment(run(["cat", f"/proc/{server_pid}/environ"]))
    version_line = f"{engine['name'].lower()}=={engine['version']}"
    cwd = run(["readlink", f"/proc/{server_pid}/cwd"]).strip()
    named = named_paths(launch["command"], cwd, model_dir)
    # A recorded path that no longer exists is left out, so the comparison fails.
    for name in launch["file_digests"]:
        path = Path(name) if name.startswith("/") else Path(cwd) / name
        if name not in named and path.exists():
            named[name] = path.resolve()
    file_digests = {name: path_digest(path) for name, path in sorted(named.items())}
    listener = listener_check(record, process_tree(server_pid, run), run)
    checks = {
        "installation_digest": installed["digest"] == engine["installation_digest"],
        "engine_version": version_line in installed["distributions"],
        "command": argv == launch["command"],
        "executable_in_installation": argv[:1] != []
        and argv[0].startswith(prefix.rstrip("/") + "/"),
        "environment": environment == launch["environment"],
        # Named paths are always digested, so equality also requires each to be recorded.
        "file_digests": file_digests == launch["file_digests"],
        "listener": listener["passed"],
    }
    return {
        "installation_digest": installed["digest"],
        "prefix": prefix,
        "command": argv,
        "environment": environment,
        "file_digests": file_digests,
        "listening_rows": listener["listening_rows"],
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
    try:
        counters = engine_counters(record, timeout)
    except Exception as exc:
        counters = {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "root": root,
        "max_model_len": max_model_len,
        "counters": counters,
        "passed": bool(same_dir and same_len and "error" not in counters),
    }


def engine_counters(record: dict, timeout: float = 30.0) -> dict:
    """Read the engine's generated-token total and running-request count."""
    root = record["endpoint"]["api_base"].rstrip("/").removesuffix("/v1")
    with urllib.request.urlopen(f"{root}/metrics", timeout=timeout) as r:
        text = r.read().decode("utf-8", errors="replace")
    totals = {GENERATION_TOKENS_METRIC: None, RUNNING_REQUESTS_METRIC: None}
    for line in text.splitlines():
        name = line.split("{", 1)[0].split(" ", 1)[0]
        if name in totals:
            value = float(line.rsplit(" ", 1)[1])
            if math.isnan(value):
                raise ValueError(f"{name} is not a number")
            totals[name] = (totals[name] or 0.0) + value
    if None in totals.values():
        raise ValueError("the engine does not expose its token counters")
    return {
        "generation_tokens": totals[GENERATION_TOKENS_METRIC],
        "running": totals[RUNNING_REQUESTS_METRIC],
    }


def endpoint_listing(record: dict, timeout: float = 30.0) -> dict:
    """The endpoint still lists the record's model name at the record's length."""
    with urllib.request.urlopen(f"{record['endpoint']['api_base']}/models", timeout=timeout) as r:
        models = json.loads(r.read()).get("data") or []
    entry = next((m for m in models if m.get("id") == record["served_model_name"]), None)
    passed = entry is not None and entry.get("max_model_len") == record["launch"]["max_model_len"]
    return {"passed": passed}


def deployment_health(
    record: dict, gpu_indices: list[int], server_pid: int, run: Callable[[list[str]], str] = _run
) -> dict:
    """One snapshot of exclusivity, the endpoint's owner, and the endpoint itself."""
    checks = {}
    for name, check in (
        ("gpu_exclusivity", lambda: gpu_exclusivity(gpu_indices, server_pid, run, snapshots=1)),
        ("listener", lambda: listener_check(record, process_tree(server_pid, run), run)),
        ("endpoint", lambda: endpoint_listing(record)),
    ):
        checks[name] = guarded(check)
    return {"checks": checks, "passed": all(c["passed"] for c in checks.values())}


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
                + "\n\nList Lean 4 tactics, one per line with a short description and "
                "an example. Do not stop or summarize. Keep going until you are cut off.",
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
    final: dict[str, Any] = {}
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
                final = event.get("response") or {}
                usage = final.get("usage") or {}
    end = time.monotonic()
    produced = int(usage.get("output_tokens", 0))
    decode_seconds = (end - first_delta) if first_delta is not None else None
    rate = produced / decode_seconds if decode_seconds else 0.0
    return {
        "input_tokens": int(usage.get("input_tokens", 0)),
        "output_tokens": produced,
        "requested_output_tokens": output_tokens,
        "status": final.get("status"),
        "incomplete_reason": (final.get("incomplete_details") or {}).get("reason"),
        "time_to_first_delta_seconds": round(first_delta - start, 3) if first_delta else None,
        "decode_seconds": round(decode_seconds, 3) if decode_seconds else None,
        "tokens_per_second": round(rate, 2),
    }


def decode_gate(
    record: dict,
    target_input_tokens: int,
    output_tokens: int,
    minimum_rate: float,
    tries: int = DECODE_TRIES,
) -> dict:
    """Pass on the first full-length measurement; a natural stop earns another try."""
    earlier: list[dict] = []
    for _ in range(tries):
        try:
            measured = stream_decode_rate(record, target_input_tokens, output_tokens)
        except Exception as exc:
            return {"passed": False, "error": f"{type(exc).__name__}: {exc}", "tries": earlier}
        # A length stop below the request means the deployment caps output itself,
        # which would turn a full-length policy response into an infrastructure
        # failure. That is final, not a reason to try again.
        capped_early = (
            measured["incomplete_reason"] in LENGTH_STOPS
            and measured["output_tokens"] < output_tokens
        )
        full_length = measured["output_tokens"] >= 0.9 * output_tokens
        measured["passed"] = (
            not capped_early
            and full_length
            and measured["input_tokens"] >= target_input_tokens
            and measured["tokens_per_second"] >= minimum_rate
        )
        measured.update(
            target_input_tokens=target_input_tokens, minimum_tokens_per_second=minimum_rate
        )
        if measured["passed"] or capped_early or full_length:
            break
        earlier.append(dict(measured))
    measured["tries"] = earlier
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
    parser.add_argument("--decode-output-tokens", type=int, default=probe.GATE_DECODE_OUTPUT_TOKENS)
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
        "engine": guarded(lambda: engine_check(record, args.server_pid, model_dir=model_dir)),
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
        "code_sha256": probe.code_digests(),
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
