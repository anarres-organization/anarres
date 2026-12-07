#!/usr/bin/env python3
"""Map qualities cited in optional JudgmentBench attorney comments."""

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

SYSTEM_PROMPT = """You are auditing optional attorney explanations from a legal
evaluation study. For each comment, identify the main quality the attorney cites and
whether that quality is explicitly represented in the supplied task rubric. Use only
the supplied text. Do not infer a preference beyond the comment and do not score the
work products. Return one JSON object following the supplied schema. Copy identifiers
exactly and quote a short phrase from the comment as evidence."""


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def _validate(result: dict[str, Any], packet: dict[str, Any], schema: dict[str, Any]) -> None:
    if result.get("task_id") != packet["task_id"]:
        raise ValueError("Model changed task_id")
    expected = {comment["annotation_id"] for comment in packet["comments"]}
    observed = {comment.get("annotation_id") for comment in result.get("comments", [])}
    if expected != observed:
        raise ValueError("Mapped comment IDs do not match the packet")
    factors = set(schema["factors"])
    coverage = set(schema["rubric_coverage"])
    confidence = set(schema["confidence_levels"])
    for comment in result["comments"]:
        if comment.get("primary_factor") not in factors:
            raise ValueError("Unknown primary factor")
        if not set(comment.get("secondary_factors", [])) <= factors:
            raise ValueError("Unknown secondary factor")
        if comment.get("rubric_coverage") not in coverage:
            raise ValueError("Unknown rubric coverage")
        if comment.get("confidence") not in confidence:
            raise ValueError("Unknown confidence")


def _select_task_ids(packets: list[dict[str, Any]], fraction: float) -> set[str]:
    if fraction >= 1.0:
        return {packet["task_id"] for packet in packets}
    count = max(1, round(len(packets) * fraction))
    ordered = sorted(
        (packet["task_id"] for packet in packets),
        key=lambda task_id: hashlib.sha256(task_id.encode("utf-8")).hexdigest(),
    )
    return set(ordered[:count])


def _request(
    base_url: str,
    api_key: str,
    model: str,
    schema: dict[str, Any],
    packet: dict[str, Any],
    timeout: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {"allowed_schema": schema, "task_packet": packet},
                    ensure_ascii=False,
                ),
            },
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
    return _extract_json(body["choices"][0]["message"]["content"]), {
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
    packets = json.loads(args.packets.read_text(encoding="utf-8"))["packets"]
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    selected_task_ids = _select_task_ids(packets, args.audit_fraction)
    for packet in packets:
        if packet["task_id"] not in selected_task_ids:
            continue
        output = args.output_dir / f"{packet['task_id']}.json"
        if output.exists():
            continue
        error: Exception | None = None
        for attempt in range(args.retries + 1):
            try:
                result, metadata = _request(
                    args.base_url,
                    api_key,
                    args.model,
                    schema,
                    packet,
                    args.timeout,
                )
                _validate(result, packet, schema)
                output.write_text(
                    json.dumps(
                        {
                            "schema_version": 1,
                            "status": "COMMENT_MAP_COMPLETE",
                            "model": args.model,
                            "task_id": packet["task_id"],
                            "mapping": result,
                            **metadata,
                        },
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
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
