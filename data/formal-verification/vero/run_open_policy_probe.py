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
names the same record. Before each attempt the pinned files and the GPUs'
exclusivity are checked again.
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
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

WRAPPER_VERSION = "1.2.0"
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
REQUIRED_REQUEST_FIELDS = ("temperature", "top_p", "developer_role_as", "replay_reasoning")


class ServingRecordError(ValueError):
    """The serving record or gate receipt cannot authorize attempts."""


class ServingProtocolError(RuntimeError):
    """The serving engine returned a response the harness must not score."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_digest(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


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
    pairs = list(zip(command, command[1:], strict=False))
    if ("--max-model-len", str(max_model_len)) not in pairs:
        raise ServingRecordError("launch.command must pass --max-model-len launch.max_model_len")
    api_base = (record.get("endpoint") or {}).get("api_base", "")
    parsed = urlparse(api_base)
    if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS:
        raise ServingRecordError("endpoint.api_base must be a loopback http URL")
    request = record.get("request") or {}
    for key in REQUIRED_REQUEST_FIELDS:
        if key not in request:
            raise ServingRecordError(f"request.{key} is required")
    if request["developer_role_as"] not in ("developer", "system"):
        raise ServingRecordError("request.developer_role_as must be developer or system")
    if not isinstance(request["replay_reasoning"], bool):
        raise ServingRecordError("request.replay_reasoning must be true or false")
    if not isinstance(record.get("prompt_addendum", ""), str):
        raise ServingRecordError("prompt_addendum must be a string")
    return record


def require_qualified_receipt(receipt: dict, record: dict) -> None:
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
    checks = receipt.get("checks") or {}
    for name in GATE_CHECKS:
        if (checks.get(name) or {}).get("passed") is not True:
            raise ServingRecordError(f"the receipt's {name} check did not pass")
    decode = checks["decode_rate"]
    if (
        decode.get("target_input_tokens", 0) < GATE_MINIMUM_INPUT_TOKENS
        or decode.get("input_tokens", 0) < GATE_MINIMUM_INPUT_TOKENS
        or decode.get("minimum_tokens_per_second", 0) < GATE_MINIMUM_TOKENS_PER_SECOND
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
            if addendum and isinstance(content, str) and not content.endswith(addendum):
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


def check_response(response: Any, max_output_tokens: int, max_model_len: int) -> dict:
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
    if not output or ("output_tokens" in usage and output_tokens == 0):
        raise ServingProtocolError("response produced no output")
    reason = (response.get("incomplete_details") or {}).get("reason")
    room = max_model_len - input_tokens if input_tokens else max_output_tokens
    at_cap = output_tokens >= max_output_tokens
    at_window = room < max_output_tokens and output_tokens >= room
    if at_window and not at_cap:
        # The deployment's context window, not the policy's per-call cap, ended the
        # output. GPT-5.6 Sol never met this limit, so it is not a policy outcome.
        raise ServingProtocolError("output was cut short by the context window")
    truncated = at_cap or reason in ("max_output_tokens", "length")
    if status == "incomplete" and not truncated:
        raise ServingProtocolError(f"response incomplete for reason {reason!r}")
    calls = [item for item in output if item.get("type") == "function_call"]
    for item in calls:
        if not item.get("name") or not item.get("call_id"):
            raise ServingProtocolError("function call without a name or call_id")
    if truncated:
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
    max_model_len = record["launch"]["max_model_len"]

    def respond(input_items: list[dict], *, api_key: str, timeout: float) -> dict:
        del api_key  # The loopback endpoint takes no credential.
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
        checked = check_response(body, harness.MAX_COMPLETION_TOKENS, max_model_len)
        if not replay:
            # Reasoning the policy will never see again must not count against the
            # harness's context budget, so it never enters the harness's history.
            checked["output"] = [i for i in checked["output"] if i.get("type") != "reasoning"]
        return checked

    return respond


def attempt_record(
    result, record: dict, record_digest: str, receipt_digest: str, harness_sha256: str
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
        "infrastructure_errors": result.infrastructure_errors,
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
    }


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
    require_qualified_receipt(receipt, record)
    receipt_digest = "sha256:" + hashlib.sha256(receipt_bytes).hexdigest()
    deployment = receipt["deployment"]
    record_digest = canonical_digest(record)
    # The sandbox receipt names the served policy rather than the harness default.
    harness.OPENAI_MODEL = record["model"]["id"]
    respond = make_responder(harness, record)
    panel = {repo["benchmark_id"]: repo for repo in harness.DEV_PANEL}
    probe_root = args.probe_root.resolve()
    probe_root.mkdir(parents=True, exist_ok=True)

    for spec in args.attempt:
        benchmark_id, mode, index = spec.split(":")
        repo = panel[benchmark_id]
        # A changed checkout or a co-tenant on the GPUs stops the queue before the
        # attempt starts, so neither can affect a recorded attempt.
        verify_pinned_files(harness_path)
        exclusivity = gate.gpu_exclusivity(
            deployment["gpus"], deployment["server_pid"], snapshots=1
        )
        if not exclusivity["passed"]:
            raise SystemExit(f"GPU exclusivity failed before {spec}: {json.dumps(exclusivity)}")
        result = harness.run_one_attempt(
            vero_root=args.vero_root.resolve(),
            vero_python=args.vero_python,
            docker_image=args.docker_image,
            benchmark_id=benchmark_id,
            benchmark_dir_name=repo["directory"],
            mode=mode,
            attempt_index=int(index),
            probe_root=probe_root,
            api_key="local",
            inference_config_digest=record_digest,
            responder=respond,
        )
        line = attempt_record(result, record, record_digest, receipt_digest, PINNED_HARNESS_SHA256)
        with open(probe_root / "results.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")


if __name__ == "__main__":
    main()
