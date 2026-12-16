#!/usr/bin/env python3
"""Run Vero development attempts for an open-weight policy through the frozen harness.

The GPT-5.6 Sol harness ``run_codex_sol_probe.py`` stays byte-identical and is
loaded only at its pinned digest, together with the sibling files it executes.
This module supplies the harness's ``responder`` hook: it sends each request to
a loopback OpenAI-compatible Responses endpoint described by a frozen serving
record, with that record's sampling settings, and it checks every response
before the harness sees it.

The harness records any responder error as an infrastructure failure. The
checks below therefore raise whenever a response could reach the harness as a
policy stop for a reason the policy did not cause: an empty or unfinished
response, a tool call the engine left as text, a function call without an
identity, or output cut short by the deployment's context window. Output cut
off at the per-call cap is a policy outcome, the same scoring rule GPT-5.6 Sol
ran under, labelled ``incomplete:max_output_tokens`` here where Sol's records
say ``stop``. A final turn with reasoning but no visible text is also scored,
as it was for Sol, and labelled ``stop:no_text``.

Attempts run only against a serving deployment whose gate receipt, written by
``qualify_open_policy_serving.py``, is qualified at the frozen thresholds and
names the same record and the same wrapper and gate source. Before each attempt
the pinned files are checked again. Before, during, and after each attempt a
monitor checks that only the server holds the GPUs, that the server owns the
endpoint's listening port, that the endpoint serves the recorded model, and that
the engine keeps generating tokens while a request is running. An attempt it
flags is recorded as an infrastructure failure and stops the queue,
and so is an attempt that hit the wall limit after a model call ran far below
the gate's decode rate.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import importlib.util
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

WRAPPER_VERSION = "1.3.0"
SERVING_SCHEMA = "anarres.formal-verification-open-policy-serving.v1"
RECEIPT_SCHEMA = "anarres.formal-verification-open-policy-serving-receipt.v1"
PINNED_HARNESS_SHA256 = "0303f110401e952778d716c4bf7a23176872a477904e51c64a798145d25f5841"
# Files the harness executes at run time. A checker revision must be pinned here
# under a new name, never by editing the released file.
PINNED_SIBLINGS = {
    "materialize_probe_task.py": "cfc7a50db42ac79935d477319c09c465ea1a2f070e6166fc0823397059fc285d",
    "serve_vibe_sandbox.py": "ab43fa8453d13b66d3ca8db2886a7c62696ed24e0819283ce700253dae728c22",
    "AnarresAxiomCheck.lean": "c67ec2542d6aa77b7d8f5ae6264331176dd152858628571503a1728c706156f0",
}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
# The harness trims at an estimated 107,616 tokens at 3.5 characters per token.
# Lean's Unicode can tokenize more densely, so the served window keeps headroom.
MINIMUM_CONTEXT_TOKENS = 196_608
# The gate thresholds a receipt must have been written under.
GATE_MINIMUM_INPUT_TOKENS = 100_000
GATE_MINIMUM_TOKENS_PER_SECOND = 30.0
GATE_MINIMUM_FIXTURE_SAMPLES = 3
# The decode check requests a full per-call response, so a deployment that caps
# output below the harness's per-call limit fails the gate.
GATE_DECODE_OUTPUT_TOKENS = 16384
GATE_DECODE_OUTPUT_FRACTION = 0.9
# Seconds between deployment checks while an attempt runs.
MONITOR_INTERVAL_SECONDS = 60.0
# A model call is slow when it takes longer than this allowance plus its output at
# half the gate's decode rate. A call that raised counts as a full-length one.
SLOW_CALL_ALLOWANCE_SECONDS = 120.0
SLOW_CALL_TOKENS_PER_SECOND = GATE_MINIMUM_TOKENS_PER_SECOND / 2
# Consecutive monitor intervals with a request running and no token generated that
# count as a stalled engine. Two intervals leave room for reading a long input.
STALL_INTERVALS = 2
# The source files whose digests a receipt and every attempt record carry.
CODE_FILES = ("run_open_policy_probe.py", "qualify_open_policy_serving.py")
GATE_CHECKS = (
    "artifact",
    "engine",
    "served_model",
    "gpu_exclusivity",
    "fixture_exchange",
    "decode_rate",
)
# Structural tool-call patterns. A prose mention of a tag does not match.
TOOL_CALL_PATTERNS = (
    re.compile(r"<tool_call>\s*[{<]"),
    re.compile(r"<function=[A-Za-z_]"),
    re.compile(r"\[TOOL_CALLS\]\s*(?:\[|\{|sandbox_)"),
    re.compile(
        r"\{\s*\"name\"\s*:\s*\"sandbox_(?:execute|read_file)\"\s*,\s*\"(?:arguments|parameters)\""
    ),
)
# A complete call block. An engine parser can return a complete call as text when a
# later call in the same response is cut off, so a truncated response is checked too.
CLOSED_TOOL_CALL_PATTERNS = (
    re.compile(r"<tool_call>\s*[{<][\s\S]*?</tool_call>"),
    re.compile(r"<function=[A-Za-z_][\s\S]*?</function>"),
)
REQUIRED_REQUEST_FIELDS = (
    "temperature",
    "top_p",
    "developer_role_as",
    "replay_reasoning",
    "thinking",
)


class ServingRecordError(ValueError):
    """The serving record or gate receipt cannot authorize attempts."""


class ServingProtocolError(RuntimeError):
    """The serving engine returned a response the harness must not score."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_digest(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def code_digests(directory: Path | None = None) -> dict[str, str]:
    """Digest the wrapper and gate source, so a changed rule changes every record."""
    directory = directory or Path(__file__).resolve().parent
    return {name: "sha256:" + sha256_file(directory / name) for name in CODE_FILES}


def verify_pinned_files(path: Path, expected_sha256: str = PINNED_HARNESS_SHA256) -> None:
    """Check the harness and every sibling it executes against their pinned digests."""
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise ServingRecordError(f"harness digest {actual} does not match {expected_sha256}")
    for name, expected in PINNED_SIBLINGS.items():
        sibling = path.parent / name
        if not sibling.is_file() or sha256_file(sibling) != expected:
            raise ServingRecordError(f"{name} does not match its pinned digest")


def load_harness(path: Path, expected_sha256: str = PINNED_HARNESS_SHA256):
    """Import the frozen harness after checking its digest and its siblings' digests."""
    verify_pinned_files(path, expected_sha256)
    # The harness imports its sibling study modules.
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    specification = importlib.util.spec_from_file_location("vero_frozen_harness", path)
    module = importlib.util.module_from_spec(specification)
    sys.modules["vero_frozen_harness"] = module
    specification.loader.exec_module(module)
    return module


def validate_serving_record(record: dict) -> dict:
    """Check the fields every attempt depends on and return the record."""
    if record.get("schema_version") != SERVING_SCHEMA:
        raise ServingRecordError(f"schema_version must be {SERVING_SCHEMA}")
    model = record.get("model") or {}
    for key in ("id", "revision", "artifact_sha256"):
        if not model.get(key):
            raise ServingRecordError(f"model.{key} is required")
    if not str(model["artifact_sha256"]).startswith("sha256:"):
        raise ServingRecordError("model.artifact_sha256 must be a sha256: digest")
    if not record.get("served_model_name"):
        raise ServingRecordError("served_model_name is required")
    engine = record.get("engine") or {}
    for key in ("name", "version", "python", "installation_digest"):
        if not engine.get(key):
            raise ServingRecordError(f"engine.{key} is required")
    launch = record.get("launch") or {}
    max_model_len = launch.get("max_model_len")
    if not isinstance(max_model_len, int) or max_model_len < MINIMUM_CONTEXT_TOKENS:
        raise ServingRecordError(f"launch.max_model_len must be at least {MINIMUM_CONTEXT_TOKENS}")
    if not launch.get("chat_template"):
        raise ServingRecordError("launch.chat_template must name the template in use")
    command = launch.get("command")
    if not isinstance(command, list) or not all(isinstance(part, str) for part in command):
        raise ServingRecordError("launch.command must be the server's exact argument list")
    if not command or not command[0].startswith("/"):
        raise ServingRecordError("launch.command must start with an absolute executable path")
    environment = launch.get("environment")
    if not isinstance(environment, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in environment.items()
    ):
        raise ServingRecordError("launch.environment must map each engine variable to its value")
    file_digests = launch.get("file_digests")
    if not isinstance(file_digests, dict) or not all(
        isinstance(value, str) and value.startswith("sha256:") for value in file_digests.values()
    ):
        raise ServingRecordError("launch.file_digests must map each file the command names")
    pairs = list(zip(command, command[1:], strict=False))
    if ("--max-model-len", str(max_model_len)) not in pairs:
        raise ServingRecordError("launch.command must pass --max-model-len launch.max_model_len")
    api_base = (record.get("endpoint") or {}).get("api_base", "")
    parsed = urlparse(api_base)
    if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS or not parsed.port:
        raise ServingRecordError("endpoint.api_base must be a loopback http URL with a port")
    request = record.get("request") or {}
    for key in REQUIRED_REQUEST_FIELDS:
        if key not in request:
            raise ServingRecordError(f"request.{key} is required")
    if request["developer_role_as"] not in ("developer", "system"):
        raise ServingRecordError("request.developer_role_as must be developer or system")
    if not isinstance(request["replay_reasoning"], bool):
        raise ServingRecordError("request.replay_reasoning must be true or false")
    if not isinstance(request["thinking"], bool):
        raise ServingRecordError("request.thinking must be true or false")
    # The thinking flag decides how a capped response is read, so it must be what the
    # request sends and what the engine is launched to separate.
    template_thinking = (request.get("chat_template_kwargs") or {}).get("enable_thinking")
    if template_thinking is not request["thinking"]:
        raise ServingRecordError("request.thinking must match chat_template_kwargs.enable_thinking")
    if request["thinking"] and not any(
        part == "--reasoning-parser" or part.startswith("--reasoning-parser=") for part in command
    ):
        raise ServingRecordError("a thinking deployment must launch with --reasoning-parser")
    if not isinstance(request["temperature"], int | float) or not isinstance(
        request["top_p"], int | float
    ):
        raise ServingRecordError("request.temperature and request.top_p must be numbers")
    if not isinstance(record.get("prompt_addendum", ""), str):
        raise ServingRecordError("prompt_addendum must be a string")
    return record


def require_qualified_receipt(receipt: dict, record: dict, code: dict | None = None) -> None:
    """Refuse attempts unless the gate qualified this exact record and code."""
    if receipt.get("schema_version") != RECEIPT_SCHEMA:
        raise ServingRecordError(f"receipt schema_version must be {RECEIPT_SCHEMA}")
    if receipt.get("qualified") is not True:
        raise ServingRecordError("the serving gate did not qualify this deployment")
    if receipt.get("serving_record_digest") != canonical_digest(record):
        raise ServingRecordError("the receipt names a different serving record")
    if receipt.get("harness_sha256") != f"sha256:{PINNED_HARNESS_SHA256}":
        raise ServingRecordError("the receipt names a different harness")
    if receipt.get("wrapper_version") != WRAPPER_VERSION:
        raise ServingRecordError("the receipt was written by a different wrapper version")
    if receipt.get("code_sha256") != (code or code_digests()):
        raise ServingRecordError("the receipt was written by different wrapper or gate source")
    checks = receipt.get("checks") or {}
    for name in GATE_CHECKS:
        if (checks.get(name) or {}).get("passed") is not True:
            raise ServingRecordError(f"the receipt's {name} check did not pass")
    decode = checks["decode_rate"]
    if (
        decode.get("target_input_tokens", 0) < GATE_MINIMUM_INPUT_TOKENS
        or decode.get("input_tokens", 0) < GATE_MINIMUM_INPUT_TOKENS
        or decode.get("minimum_tokens_per_second", 0) < GATE_MINIMUM_TOKENS_PER_SECOND
        or decode.get("tokens_per_second", 0) < GATE_MINIMUM_TOKENS_PER_SECOND
        or decode.get("requested_output_tokens", 0) < GATE_DECODE_OUTPUT_TOKENS
        or decode.get("output_tokens", 0)
        < GATE_DECODE_OUTPUT_FRACTION * decode.get("requested_output_tokens", 0)
    ):
        raise ServingRecordError("the receipt's decode check ran below the frozen thresholds")
    if len(checks["fixture_exchange"].get("samples") or []) < GATE_MINIMUM_FIXTURE_SAMPLES:
        raise ServingRecordError("the receipt's fixture check ran too few samples")
    deployment = receipt.get("deployment") or {}
    if not isinstance(deployment.get("server_pid"), int) or not deployment.get("gpus"):
        raise ServingRecordError("the receipt does not name the server process and GPUs")


def prepare_input(input_items: list[dict], record: dict) -> list[dict]:
    """Apply the record's role, reasoning-replay, and prompt-addendum rules."""
    request = record["request"]
    addendum = record.get("prompt_addendum", "")
    prepared = []
    for item in input_items:
        if item.get("type") == "reasoning" and not request["replay_reasoning"]:
            continue
        item = copy.deepcopy(item)
        if item.get("role") == "developer":
            content = item.get("content")
            # The harness keeps its own list and this works on a copy, so the
            # addendum is appended once per request.
            if addendum and isinstance(content, str):
                item["content"] = content + "\n\n" + addendum
            item["role"] = request["developer_role_as"]
        prepared.append(item)
    return prepared


def build_payload(input_items: list[dict], record: dict, tools: list, max_tokens: int) -> dict:
    request = record["request"]
    payload: dict[str, Any] = {
        "model": record["served_model_name"],
        "input": prepare_input(input_items, record),
        "tools": tools,
        "max_output_tokens": max_tokens,
        "temperature": request["temperature"],
        "top_p": request["top_p"],
        "store": False,
    }
    if request.get("reasoning_effort"):
        payload["reasoning"] = {"effort": request["reasoning_effort"]}
    for key in ("top_k", "presence_penalty", "chat_template_kwargs"):
        if request.get(key) is not None:
            payload[key] = request[key]
    return payload


def _texts(item: dict) -> list[str]:
    texts = []
    for key in ("content", "summary"):
        for part in item.get(key) or []:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                texts.append(part["text"])
    return texts


def _has_tool_call_text(text: str) -> bool:
    return any(pattern.search(text) for pattern in TOOL_CALL_PATTERNS)


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def check_response(
    response: Any, max_output_tokens: int, max_model_len: int, thinking: bool = True
) -> dict:
    """Raise on a response the harness would otherwise score wrongly."""
    if not isinstance(response, dict):
        raise ServingProtocolError("response is not a JSON object")
    if response.get("error"):
        raise ServingProtocolError(f"response error: {response['error']}")
    status = response.get("status")
    if status not in ("completed", "incomplete"):
        raise ServingProtocolError(f"response status {status!r} is not final")
    output = response.get("output")
    if not isinstance(output, list):
        raise ServingProtocolError("response has no output list")
    usage = response.get("usage") or {}
    output_tokens, input_tokens = _int(usage.get("output_tokens")), _int(usage.get("input_tokens"))
    # Without both counts a context-window cut cannot be told from the policy's cap.
    if output_tokens <= 0 or input_tokens <= 0:
        raise ServingProtocolError("response does not report positive token usage")
    if not output:
        raise ServingProtocolError("response produced no output")
    reason = (response.get("incomplete_details") or {}).get("reason")
    at_cap = output_tokens >= max_output_tokens
    if not at_cap and (
        reason in ("max_output_tokens", "length") or input_tokens + output_tokens >= max_model_len
    ):
        # Output ended at a limit below the policy's per-call cap, most likely the
        # deployment's context window. GPT-5.6 Sol never met such a limit, so it is
        # not a policy outcome.
        raise ServingProtocolError("output was cut short below the per-call cap")
    if status == "incomplete" and not at_cap:
        raise ServingProtocolError(f"response incomplete for reason {reason!r}")
    calls = [item for item in output if item.get("type") == "function_call"]
    for item in calls:
        # A parsed call always gets its identity from the engine, truncated or not.
        if not item.get("name") or not item.get("call_id"):
            raise ServingProtocolError("function call without a name or call_id")
    # With thinking on, a capped response without a separate reasoning item may be
    # unterminated thinking returned as text, where a drafted call is not a fault.
    reasoning_split = not thinking or any(item.get("type") == "reasoning" for item in output)
    if at_cap and reasoning_split:
        for item in output:
            texts = _texts(item) if item.get("type") == "message" else []
            if any(p.search(text) for text in texts for p in CLOSED_TOOL_CALL_PATTERNS):
                raise ServingProtocolError("complete tool call left as text at the output cap")
    if at_cap:
        # The policy reached the per-call output cap. Whatever it left unfinished,
        # including a half-written tool call, is its own outcome under the rule
        # GPT-5.6 Sol ran under.
        response["stop_reason"] = "incomplete:max_output_tokens"
        return response
    scanned = ("message",) if calls else ("message", "reasoning")
    for item in output:
        if item.get("type") in scanned and any(_has_tool_call_text(t) for t in _texts(item)):
            raise ServingProtocolError(f"unparsed tool call in {item.get('type')} text")
    if not calls:
        spoken = any(
            text.strip()
            for item in output
            if item.get("type") == "message"
            for text in _texts(item)
        )
        # A final turn with reasoning but no visible text was scored for GPT-5.6 Sol.
        response["stop_reason"] = "stop" if spoken else "stop:no_text"
    return response


def make_responder(harness, record: dict):
    """Return a responder with the frozen harness's call signature."""
    replay = record["request"]["replay_reasoning"]
    thinking = record["request"]["thinking"]
    max_model_len = record["launch"]["max_model_len"]
    calls: list[dict] = []

    def respond(input_items: list[dict], *, api_key: str, timeout: float) -> dict:
        del api_key  # The loopback endpoint takes no credential.
        timing = {"start": time.monotonic(), "seconds": None, "output_tokens": None}
        calls.append(timing)
        try:
            body = send(input_items, timeout)
        finally:
            timing["seconds"] = round(time.monotonic() - timing["start"], 3)
        timing["output_tokens"] = _int((body.get("usage") or {}).get("output_tokens"))
        checked = check_response(body, harness.MAX_COMPLETION_TOKENS, max_model_len, thinking)
        if not replay:
            # Reasoning the policy will never see again must not count against the
            # harness's context budget, so it never enters the harness's history.
            checked["output"] = [i for i in checked["output"] if i.get("type") != "reasoning"]
        return checked

    def send(input_items: list[dict], timeout: float) -> Any:
        payload = build_payload(input_items, record, harness.TOOLS, harness.MAX_COMPLETION_TOKENS)
        request = urllib.request.Request(
            f"{record['endpoint']['api_base']}/responses",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            detail = ""
            with contextlib.suppress(Exception):
                detail = exc.read().decode("utf-8", errors="replace")[:2000]
            exc.close()
            lowered = detail.lower()
            # The harness trims its context once when the error names an overflow.
            if "maximum context length" in lowered or "prompt is too long" in lowered:
                detail = "context_length_exceeded: " + detail
            raise RuntimeError(f"local HTTP {exc.code}: {detail}") from exc
        if not isinstance(body, dict):
            raise ServingProtocolError("response is not a JSON object")
        return body

    respond.calls = calls
    return respond


def slow_calls(calls: list[dict], max_output_tokens: int) -> list[dict]:
    """Model calls that ran far below the gate's decode rate."""
    slow = []
    for call in calls:
        tokens = call["output_tokens"] or max_output_tokens
        allowed = SLOW_CALL_ALLOWANCE_SECONDS + tokens / SLOW_CALL_TOKENS_PER_SECOND
        if call["seconds"] is not None and call["seconds"] > allowed:
            slow.append({"seconds": call["seconds"], "output_tokens": call["output_tokens"]})
    return slow


def attempt_record(
    result,
    record: dict,
    record_digest: str,
    receipt_digest: str,
    harness_sha256: str,
    code_sha256: dict,
) -> dict:
    return {
        "attempt_id": result.attempt_id,
        "benchmark_id": result.benchmark_id,
        "mode": result.mode,
        "turns": result.turns,
        "input_tokens": result.input_tokens,
        "cached_input_tokens": result.cached_input_tokens,
        "output_tokens": result.output_tokens,
        "reasoning_output_tokens": result.reasoning_output_tokens,
        "tool_calls": result.tool_calls,
        "wall_seconds": round(result.wall_seconds, 2),
        "stop_reason": result.stop_reason,
        "infrastructure_errors": list(result.infrastructure_errors),
        "integrity_errors": result.integrity_errors,
        "scored": result.scored,
        "materialization": result.materialization,
        "grade": result.grade,
        "model_id": record["model"]["id"],
        "model_revision": record["model"]["revision"],
        "model_artifact_sha256": record["model"]["artifact_sha256"],
        "serving_record_digest": record_digest,
        "serving_receipt_digest": receipt_digest,
        "harness_sha256": f"sha256:{harness_sha256}",
        "wrapper_version": WRAPPER_VERSION,
        "code_sha256": code_sha256,
    }


class StallTracker:
    """Flag an engine that holds a running request without generating tokens.

    A hung engine still answers the model listing and keeps its GPU processes and
    socket, so only its token counter shows that it stopped.
    """

    def __init__(self, intervals: int = STALL_INTERVALS):
        self.intervals = intervals
        self.reset()

    def reset(self) -> None:
        self.previous: dict | None = None
        self.stalled = 0

    def observe(self, counters: dict) -> dict:
        previous, self.previous = self.previous, counters
        running = counters["running"] > 0 and (previous or {}).get("running", 0) > 0
        idle = (
            previous is not None and counters["generation_tokens"] <= previous["generation_tokens"]
        )
        self.stalled = self.stalled + 1 if running and idle else 0
        return {
            **counters,
            "stalled_intervals": self.stalled,
            "passed": self.stalled < self.intervals,
        }


class DeploymentMonitor:
    """Check the deployment at a fixed interval while an attempt runs, then once more."""

    def __init__(self, check, interval_seconds: float = MONITOR_INTERVAL_SECONDS):
        self.check = check
        self.interval_seconds = interval_seconds
        self.observations: list[dict] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _observe(self) -> None:
        try:
            observation = self.check()
            if not isinstance(observation, dict):
                observation = {"passed": False, "error": f"check returned {observation!r}"}
        except Exception as exc:
            observation = {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
        self.observations.append({**observation, "at": time.time()})

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            self._observe()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc_info):
        self._stop.set()
        self._thread.join()
        self._observe()

    def summary(self) -> dict:
        failed = [o for o in self.observations if not o.get("passed")]
        return {
            "checks": len(self.observations),
            "failed": failed[:10],
            "passed": bool(self.observations) and not failed,
        }


def flag_deployment(line: dict, deployment_checks: dict, slow: list[dict]) -> dict:
    """Record a deployment fault as an infrastructure failure of the attempt.

    A failed deployment check always counts. A slow model call counts only when the
    attempt ended at the wall limit, the one outcome that slowness can decide.
    """
    line["deployment_checks"] = deployment_checks
    line["slow_calls"] = slow
    faults = []
    if not deployment_checks["passed"]:
        faults.append("deployment check failed during or after the attempt")
    if slow and line["stop_reason"] == "wall_time_limit":
        faults.append("attempt hit the wall limit after a model call ran below the gate rate")
    if faults:
        line["harness_stop_reason"] = line["stop_reason"]
        line["stop_reason"] = "infrastructure_error"
        line["scored"] = False
        line["infrastructure_errors"].extend(faults)
    return line


def run_attempts(
    specs: list[str],
    *,
    harness,
    harness_path: Path,
    record: dict,
    receipt_digest: str,
    deployment_check,
    run_attempt,
    results_path: Path,
    code_sha256: dict,
    calls: list[dict] | None = None,
    reset=None,
    interval_seconds: float = MONITOR_INTERVAL_SECONDS,
) -> None:
    """Run each attempt between deployment checks, and stop the queue on any failure."""
    record_digest = canonical_digest(record)
    panel = {repo["benchmark_id"]: repo for repo in harness.DEV_PANEL}
    for spec in specs:
        benchmark_id, mode, index = spec.split(":")
        repo = panel[benchmark_id]
        verify_pinned_files(harness_path)
        before = deployment_check()
        if not before.get("passed"):
            raise SystemExit(f"deployment check failed before {spec}: {json.dumps(before)}")
        if calls is not None:
            calls.clear()
        if reset is not None:
            reset()
        with DeploymentMonitor(deployment_check, interval_seconds) as monitor:
            result = run_attempt(benchmark_id, repo["directory"], mode, int(index))
        line = attempt_record(
            result, record, record_digest, receipt_digest, PINNED_HARNESS_SHA256, code_sha256
        )
        slow = slow_calls(calls or [], harness.MAX_COMPLETION_TOKENS)
        line = flag_deployment(line, monitor.summary(), slow)
        with open(results_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
        if line["stop_reason"] == "infrastructure_error" and "harness_stop_reason" in line:
            raise SystemExit(f"deployment fault during or after {spec}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--harness", type=Path, required=True)
    parser.add_argument("--serving-record", type=Path, required=True)
    parser.add_argument("--serving-receipt", type=Path, required=True)
    parser.add_argument("--vero-root", type=Path, required=True)
    parser.add_argument("--vero-python", required=True)
    parser.add_argument("--docker-image", required=True)
    parser.add_argument("--probe-root", type=Path, required=True)
    parser.add_argument(
        "--attempt", action="append", required=True, help="benchmark_id:mode:index, repeatable"
    )
    args = parser.parse_args()

    import qualify_open_policy_serving as gate  # The gate imports this module.

    harness_path = args.harness.resolve()
    harness = load_harness(harness_path)
    record = validate_serving_record(json.loads(args.serving_record.read_text(encoding="utf-8")))
    receipt_bytes = args.serving_receipt.read_bytes()
    receipt = json.loads(receipt_bytes)
    # The source digests are read once, so every record names the code that ran.
    code_sha256 = code_digests()
    require_qualified_receipt(receipt, record, code_sha256)
    receipt_digest = "sha256:" + hashlib.sha256(receipt_bytes).hexdigest()
    deployment = receipt["deployment"]
    record_digest = canonical_digest(record)
    # The sandbox receipt names the served policy rather than the harness default.
    harness.OPENAI_MODEL = record["model"]["id"]
    respond = make_responder(harness, record)
    probe_root = args.probe_root.resolve()
    probe_root.mkdir(parents=True, exist_ok=True)

    stall = StallTracker()

    def deployment_check() -> dict:
        health = gate.deployment_health(record, deployment["gpus"], deployment["server_pid"])
        try:
            progress = stall.observe(gate.engine_counters(record))
        except Exception as exc:
            progress = {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
        return {**health, "progress": progress, "passed": health["passed"] and progress["passed"]}

    def run_attempt(benchmark_id: str, directory: str, mode: str, index: int):
        return harness.run_one_attempt(
            vero_root=args.vero_root.resolve(),
            vero_python=args.vero_python,
            docker_image=args.docker_image,
            benchmark_id=benchmark_id,
            benchmark_dir_name=directory,
            mode=mode,
            attempt_index=index,
            probe_root=probe_root,
            api_key="local",
            inference_config_digest=record_digest,
            responder=respond,
        )

    run_attempts(
        args.attempt,
        harness=harness,
        harness_path=harness_path,
        record=record,
        receipt_digest=receipt_digest,
        deployment_check=deployment_check,
        run_attempt=run_attempt,
        results_path=probe_root / "results.jsonl",
        code_sha256=code_sha256,
        calls=respond.calls,
        reset=stall.reset,
    )


if __name__ == "__main__":
    main()
