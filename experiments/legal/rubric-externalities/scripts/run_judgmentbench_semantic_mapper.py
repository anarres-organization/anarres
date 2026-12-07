#!/usr/bin/env python3
"""Map JudgmentBench task demands and rubric coverage through an OpenAI-compatible API."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SYSTEM_PROMPT = """You are mapping legal evaluation tasks for measurement research.
Classify only what the supplied task, prompt, and rubric items support. Do not score
model outputs, infer attorney preferences, or decide which qualities the rubric
misses. Return one JSON object that follows the supplied schema. Copy every task_id
and rubric_item_id exactly. Use a short quotation from the supplied text as evidence
for each positive task demand and each rubric judgment. Mark confidence low when the
text does not clearly support a label."""


def _stable_sample(task_id: str, fraction: float) -> bool:
    value = int(hashlib.sha256(task_id.encode("utf-8")).hexdigest()[:16], 16)
    return value / 16**16 < fraction


def _select_task_ids(packets: list[dict[str, Any]], fraction: float) -> set[str]:
    if fraction >= 1.0:
        return {packet["task_id"] for packet in packets}
    count = max(1, round(len(packets) * fraction))
    ordered = sorted(
        (packet["task_id"] for packet in packets),
        key=lambda task_id: hashlib.sha256(task_id.encode("utf-8")).hexdigest(),
    )
    return set(ordered[:count])


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def _validate(result: dict[str, Any], packet: dict[str, Any], schema: dict[str, Any]) -> None:
    axes = set(schema["task_axes"])
    directions = set(schema["rubric_item_directions"])
    judgments = set(schema["judgment_types"])
    confidences = set(schema["confidence_levels"])
    if result.get("task_id") != packet["task_id"]:
        raise ValueError("Model changed task_id")
    demand = result.get("task_demand", {})
    levels = demand.get("axis_levels", {})
    if set(levels) != axes or any(value not in (0, 1, 2) for value in levels.values()):
        raise ValueError("task_demand.axis_levels violates the schema")
    axis_evidence = demand.get("axis_evidence", {})
    positive_axes = {axis for axis, level in levels.items() if level > 0}
    if not isinstance(axis_evidence, dict) or not set(axis_evidence) <= positive_axes:
        raise ValueError("task_demand.axis_evidence may cover only positive axes")
    if not set(demand.get("judgment_types", [])) <= judgments:
        raise ValueError("Unknown judgment type")
    if demand.get("confidence") not in confidences:
        raise ValueError("Unknown task-demand confidence")
    expected = {item["rubric_item_id"] for item in packet["rubric_items"]}
    observed = {item.get("rubric_item_id") for item in result.get("rubric_items", [])}
    if expected != observed:
        raise ValueError("Mapped rubric item IDs do not match the packet")
    for item in result["rubric_items"]:
        if item.get("primary_axis") not in axes:
            raise ValueError("Unknown primary axis")
        if not set(item.get("secondary_axes", [])) <= axes:
            raise ValueError("Unknown secondary axis")
        if item.get("direction") not in directions:
            raise ValueError("Unknown rubric direction")
        if not isinstance(item.get("requires_professional_judgment"), bool):
            raise ValueError("requires_professional_judgment must be boolean")
        if item.get("confidence") not in confidences:
            raise ValueError("Unknown rubric confidence")


def _request(
    *,
    base_url: str,
    api_key: str,
    model: str,
    schema: dict[str, Any],
    packet: dict[str, Any],
    timeout: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    user_content = json.dumps(
        {
            "allowed_schema": schema,
            "task_packet": packet,
        },
        ensure_ascii=False,
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0,
        "max_completion_tokens": 12000,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
        headers = dict(response.headers.items())
    content = body["choices"][0]["message"]["content"]
    return _extract_json(content), {
        "request_id": body.get("id"),
        "returned_model": body.get("model"),
        "usage": body.get("usage", {}),
        "gateway_usage": {
            "response_cost_usd": headers.get("x-litellm-response-cost"),
            "key_spend_usd": headers.get("x-litellm-key-spend"),
            "key_max_budget_usd": headers.get("x-litellm-key-max-budget"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--packets", required=True, type=Path)
    parser.add_argument("--schema", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--model", default="DeepSeek-V3.2")
    parser.add_argument("--audit-fraction", type=float, default=1.0)
    parser.add_argument("--base-url", default=os.getenv("ANARRES_GATEWAY_BASE_URL", ""))
    parser.add_argument("--api-key-env", default="ANARRES_GATEWAY_API_KEY")
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--retries", type=int, default=2)
    args = parser.parse_args()

    api_key = os.getenv(args.api_key_env, "")
    if not args.base_url or not api_key:
        raise SystemExit(
            f"Set ANARRES_GATEWAY_BASE_URL and {args.api_key_env}; "
            "credentials are never written to output."
        )
    packet_document = json.loads(args.packets.read_text(encoding="utf-8"))
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    selected_task_ids = _select_task_ids(packet_document["packets"], args.audit_fraction)

    for packet in packet_document["packets"]:
        if packet["task_id"] not in selected_task_ids:
            continue
        output = args.output_dir / f"{packet['task_id']}.json"
        if output.exists():
            continue
        error: Exception | None = None
        for attempt in range(args.retries + 1):
            try:
                result, metadata = _request(
                    base_url=args.base_url,
                    api_key=api_key,
                    model=args.model,
                    schema=schema,
                    packet=packet,
                    timeout=args.timeout,
                )
                _validate(result, packet, schema)
                record = {
                    "schema_version": 1,
                    "status": "SEMANTIC_MAP_COMPLETE",
                    "model": args.model,
                    "returned_model": metadata["returned_model"],
                    "request_id": metadata["request_id"],
                    "temperature": 0,
                    "task_id": packet["task_id"],
                    "mapping": result,
                    "usage": metadata["usage"],
                    "gateway_usage": metadata["gateway_usage"],
                }
                output.write_text(
                    json.dumps(record, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                error = None
                break
            except (ValueError, KeyError, json.JSONDecodeError, urllib.error.URLError) as exc:
                error = exc
                if attempt < args.retries:
                    time.sleep(2**attempt)
        if error is not None:
            raise RuntimeError(f"Failed {packet['task_id']}: {error}") from error


if __name__ == "__main__":
    main()
