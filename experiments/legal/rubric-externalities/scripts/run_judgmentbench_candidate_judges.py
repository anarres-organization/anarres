#!/usr/bin/env python3
"""Run candidate judges on a frozen JudgmentBench split without opening labels."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


SYSTEM_PROMPT = """You are a careful legal evaluator. Choose which answer better satisfies the task, using the task prompt and documents as the source of truth.

Return a JSON object with exactly these top-level fields:
- preferred_result
- comments_a
- comments_b

Rules:
- preferred_result must be exactly "A" or "B".
- comments_a is for comments on version A only.
- comments_b is for comments on version B only.
- If there are no comments for a side, use null.
- Do not include any top-level fields other than preferred_result, comments_a, and comments_b.
- Version A below is the answer referred to by preferred_result = "A".
- Version B below is the answer referred to by preferred_result = "B".
- Do not relabel, reorder, or rename the versions."""


RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "preferred_result": {"type": "string", "enum": ["A", "B"]},
        "comments_a": {"type": ["string", "null"]},
        "comments_b": {"type": ["string", "null"]},
    },
    "required": ["preferred_result", "comments_a", "comments_b"],
}


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_prompt(task: dict[str, str], context: str, output_a: str, output_b: str) -> str:
    return f"""Task prompt:
{task['prompt']}

Reference documents:
{context or '[No supporting documents]'}

Version A:
{output_a}

Version B:
{output_b}
"""


def call_gateway(
    *,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    timeout: int,
    max_completion_tokens: int,
) -> tuple[dict, dict]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "max_completion_tokens": max_completion_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "judgmentbench_comparative_judgment",
                "strict": True,
                "schema": RESPONSE_SCHEMA,
            },
        },
    }
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read())
            headers = {key.lower(): value for key, value in response.headers.items()}
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:2000]
        raise RuntimeError(f"gateway HTTP {error.code}: {detail}") from error
    choice = body["choices"][0]
    content = choice["message"].get("content")
    if isinstance(content, list):
        content = "".join(
            item.get("text", "") for item in content if isinstance(item, dict)
        )
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError(
            "judge returned no visible JSON content "
            f"(finish_reason={choice.get('finish_reason')!r}, "
            f"message_keys={sorted(choice['message'])})"
        )
    result = json.loads(content)
    if result.get("preferred_result") not in {"A", "B"}:
        raise ValueError("judge returned an invalid preferred_result")
    return result, {
        "elapsed_seconds": time.monotonic() - started,
        "usage": body.get("usage", {}),
        "response_cost": headers.get("x-litellm-response-cost"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument(
        "--task-ids",
        nargs="*",
        help="Optional development-only task filter for a format and cost pilot.",
    )
    parser.add_argument("--split", choices=("development", "holdout"), default="development")
    parser.add_argument("--holdout-unlock", type=Path)
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--max-comparisons", type=int)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--max-completion-tokens", type=int, default=2400)
    parser.add_argument(
        "--retry-errors-from",
        type=Path,
        help="Run only the exact failed jobs recorded by an earlier immutable run.",
    )
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", ""))
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    if args.split == "holdout":
        if args.holdout_unlock is None:
            raise ValueError("holdout inference requires a frozen judge-protocol unlock record")
        unlock = json.loads(args.holdout_unlock.read_text())
        if unlock.get("status") != "JUDGES_FROZEN__HOLDOUT_UNLOCKED":
            raise ValueError("holdout unlock status is not JUDGES_FROZEN__HOLDOUT_UNLOCKED")
        if args.models != unlock.get("holdout_models"):
            raise ValueError("holdout model list differs from the frozen protocol")
        if args.repetitions != unlock.get("repetitions"):
            raise ValueError("holdout repetition count differs from the frozen protocol")
        prompt_sha256 = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
        if prompt_sha256 != unlock.get("prompt_sha256"):
            raise ValueError("holdout prompt differs from the frozen protocol")

    panel = json.loads(args.panel.read_text())
    selected = [row for row in panel["annotations"] if row["split"] == args.split]
    if args.task_ids:
        if args.split != "development":
            raise ValueError("task filtering is limited to development pilots")
        selected = [row for row in selected if row["task_id"] in set(args.task_ids)]
    if args.max_comparisons is not None:
        selected = selected[: args.max_comparisons]
    tasks = {row["task_id"]: row for row in rows(args.tasks)}
    outputs = {row["output_id"]: row["output_text"] for row in rows(args.outputs)}
    context_artifact = json.loads(args.context.read_text())

    jobs = []
    estimated_characters = 0
    for panel_row in selected:
        task_id = panel_row["task_id"]
        original = (
            panel_row["option_a_output_id"],
            panel_row["option_b_output_id"],
        )
        for order, output_ids in (("original", original), ("swapped", original[::-1])):
            prompt = build_prompt(
                tasks[task_id],
                context_artifact["tasks"][task_id]["retrieved_text"],
                outputs[output_ids[0]],
                outputs[output_ids[1]],
            )
            for repetition in range(1, args.repetitions + 1):
                for model in args.models:
                    estimated_characters += len(SYSTEM_PROMPT) + len(prompt)
                    jobs.append(
                        {
                            "annotation_id": panel_row["annotation_id"],
                            "task_id": task_id,
                            "model": model,
                            "order": order,
                            "repetition": repetition,
                            "output_a_id": output_ids[0],
                            "output_b_id": output_ids[1],
                            "prompt": prompt,
                        }
                    )

    if args.retry_errors_from:
        earlier = json.loads(args.retry_errors_from.read_text())
        failed = {
            (
                row["annotation_id"],
                row["model"],
                row["order"],
                row["repetition"],
            )
            for row in earlier.get("errors", [])
        }
        jobs = [
            row
            for row in jobs
            if (row["annotation_id"], row["model"], row["order"], row["repetition"])
            in failed
        ]

    run = {
        "artifact": "JUDGMENTBENCH_CANDIDATE_JUDGE_RUN_V1",
        "status": "DRY_RUN" if not args.execute else "COMPLETE",
        "split": args.split,
        "models": args.models,
        "comparisons": len(selected),
        "jobs": len(jobs),
        "estimated_input_tokens_characters_divided_by_four": round(estimated_characters / 4),
        "repetitions": args.repetitions,
        "max_completion_tokens": args.max_completion_tokens,
        "retry_errors_from": (
            sha256(args.retry_errors_from) if args.retry_errors_from else None
        ),
        "presentation_orders": ["original", "swapped"],
        "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        "input_sha256": {
            "panel": sha256(args.panel),
            "tasks": sha256(args.tasks),
            "outputs": sha256(args.outputs),
            "context": sha256(args.context),
        },
        "results": [],
    }
    if not args.execute:
        args.output.write_text(json.dumps(run, indent=2, sort_keys=True) + "\n")
        return

    api_key = os.environ.get(args.api_key_env, "")
    if not api_key or not args.base_url:
        raise ValueError("execution requires a base URL and API key")

    def execute(job: dict) -> dict:
        judgment, metadata = call_gateway(
            base_url=args.base_url,
            api_key=api_key,
            model=job["model"],
            prompt=job["prompt"],
            timeout=args.timeout,
            max_completion_tokens=args.max_completion_tokens,
        )
        return {
            **{key: value for key, value in job.items() if key != "prompt"},
            "judgment": judgment,
            "metadata": metadata,
        }

    errors = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(execute, job): job for job in jobs}
        for future in as_completed(futures):
            try:
                run["results"].append(future.result())
            except Exception as error:  # Preserve other calls and the failed job identity.
                job = futures[future]
                errors.append(
                    {
                        **{key: value for key, value in job.items() if key != "prompt"},
                        "error_type": type(error).__name__,
                        "error": str(error)[:2000],
                    }
                )
    run["results"].sort(
        key=lambda row: (
            row["annotation_id"],
            row["model"],
            row["order"],
            row["repetition"],
        )
    )
    run["errors"] = sorted(
        errors,
        key=lambda row: (
            row["annotation_id"],
            row["model"],
            row["order"],
            row["repetition"],
        ),
    )
    if errors:
        run["status"] = "COMPLETE_WITH_ERRORS"
    args.output.write_text(json.dumps(run, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
