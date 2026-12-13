"""Execute and verify an external robotics policy runner."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import threading
from pathlib import Path
from typing import Any, BinaryIO

from anarres.core import sha256_digest

from .contract import RoboticsContractError, SourceDescription
from .planning import validate_record

MAX_LOG_BYTES = 1_000_000


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RoboticsContractError(f"{path.name} must contain one JSON object")
    return value


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _artifact_path(run: Path, value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        raise RoboticsContractError("runner artifact paths must be relative")
    resolved = (run / candidate).resolve()
    try:
        resolved.relative_to(run.resolve())
    except ValueError as error:
        raise RoboticsContractError("runner artifact path escapes the run directory") from error
    if not resolved.is_file():
        raise RoboticsContractError(f"runner artifact is missing: {value}")
    return resolved


def _drain(stream: BinaryIO, destination: Path) -> None:
    """Drain a runner stream while retaining only a bounded prefix."""

    retained = 0
    with destination.open("wb") as output:
        while chunk := stream.read(64 * 1024):
            if retained < MAX_LOG_BYTES:
                piece = chunk[: MAX_LOG_BYTES - retained]
                output.write(piece)
                retained += len(piece)


def _terminate_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    if os.name == "posix":
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
    else:  # pragma: no cover - exercised by the Windows release workflow
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            check=False,
            capture_output=True,
        )


def _launch(command: list[str], run: Path, timeout: int) -> None:
    process = subprocess.Popen(
        command,
        cwd=run,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=os.name == "posix",
    )
    assert process.stdout is not None and process.stderr is not None
    threads = [
        threading.Thread(target=_drain, args=(process.stdout, run / "runner.stdout")),
        threading.Thread(target=_drain, args=(process.stderr, run / "runner.stderr")),
    ]
    for thread in threads:
        thread.start()
    try:
        return_code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        _terminate_tree(process)
        process.wait()
        raise RoboticsContractError(f"policy runner exceeded {timeout} seconds") from error
    finally:
        for thread in threads:
            thread.join()
        process.stdout.close()
        process.stderr.close()
    if return_code != 0:
        raise RoboticsContractError(f"policy runner exited with status {return_code}")


def _load_attempts(path: Path) -> list[dict[str, Any]]:
    attempts: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            raise RoboticsContractError(f"attempts line {line_number} is not valid JSON") from error
        if not isinstance(value, dict):
            raise RoboticsContractError(f"attempts line {line_number} must be an object")
        validate_record("probe-attempt.v1.schema.json", value)
        attempts.append(value)
    return attempts


def verify_run(
    run: Path,
    request: dict[str, Any],
    plan: dict[str, Any],
    description: SourceDescription,
) -> dict[str, Any]:
    """Verify runner output before accepting any scientific attempt."""

    result_path = run / "result.json"
    if not result_path.is_file():
        raise RoboticsContractError("policy runner did not write result.json")
    result = _read_json(result_path)
    validate_record("policy-runner-result.v1.schema.json", result)
    if result["plan_sha256"] != plan["plan_sha256"]:
        raise RoboticsContractError("runner result is bound to a different probe plan")

    attempts_path = _artifact_path(run, result["attempts"]["path"])
    if _file_digest(attempts_path) != result["attempts"]["sha256"]:
        raise RoboticsContractError("attempt-record digest does not match its content")
    attempts = _load_attempts(attempts_path)
    if result["attempt_count"] != len(attempts):
        raise RoboticsContractError("runner result reports the wrong attempt count")
    if len(attempts) != len(plan["attempts"]):
        raise RoboticsContractError("runner did not return every planned attempt exactly once")

    expected_costs = set(description.cost_fields)
    seen_artifacts: set[Path] = {attempts_path}
    for expected, attempt in zip(plan["attempts"], attempts, strict=True):
        identity = {key: attempt[key] for key in expected}
        if identity != expected:
            raise RoboticsContractError("runner attempts do not match the ordered probe plan")
        if attempt["plan_sha256"] != plan["plan_sha256"]:
            raise RoboticsContractError("attempt is bound to a different probe plan")
        if set(attempt["costs"]) != expected_costs:
            raise RoboticsContractError("attempt costs do not match the source contract")
        if (
            attempt["control_steps"] is not None
            and attempt["control_steps"] > request["limits"]["max_steps"]
        ):
            raise RoboticsContractError("attempt exceeds the source control-step limit")
        artifact = _artifact_path(run, attempt["artifact"]["path"])
        if artifact in seen_artifacts:
            raise RoboticsContractError("runner reused an artifact path")
        seen_artifacts.add(artifact)
        if _file_digest(artifact) != attempt["artifact"]["sha256"]:
            raise RoboticsContractError("attempt artifact digest does not match its content")

    return {
        "status": "verified",
        "run": str(run),
        "plan_sha256": plan["plan_sha256"],
        "attempts": len(attempts),
        "scientific_failures": sum(
            attempt["infrastructure"]["status"] == "ok" and not attempt["success"]
            for attempt in attempts
        ),
        "infrastructure_failures": sum(
            attempt["infrastructure"]["status"] != "ok" for attempt in attempts
        ),
        "candidate_outcomes_opened": False,
    }


def execute(
    *,
    plan_directory: Path,
    runs_directory: Path,
    runner: Path,
    description: SourceDescription,
) -> dict[str, Any]:
    """Run one frozen plan in a fresh content-addressed directory."""

    request = _read_json(plan_directory / "request.json")
    plan = _read_json(plan_directory / "plan.json")
    validate_record("policy-runner-request.v1.schema.json", request)
    validate_record("probe-plan.v1.schema.json", plan)
    if sha256_digest(request) != plan["request_sha256"]:
        raise RoboticsContractError("request content does not match the probe plan")
    unsigned = dict(plan)
    unsigned.pop("plan_sha256")
    if sha256_digest(unsigned) != plan["plan_sha256"]:
        raise RoboticsContractError("probe-plan digest does not match its content")
    if request["source"]["content_digest"] != description.content_digest:
        raise RoboticsContractError("source content changed after probe planning")
    if request["evaluation_contract_digest"] != description.evaluation_contract_digest:
        raise RoboticsContractError("evaluation contract changed after probe planning")

    run = runs_directory.resolve() / plan["plan_sha256"].removeprefix("sha256:")
    if run.exists():
        raise RoboticsContractError("content-addressed run directory already exists")
    run.mkdir(parents=True)
    command = [
        str(runner.resolve()),
        "--request",
        str((plan_directory / "request.json").resolve()),
        "--plan",
        str((plan_directory / "plan.json").resolve()),
        "--output",
        str(run),
    ]
    _launch(command, run, request["limits"]["wall_clock_seconds"])
    return verify_run(run, request, plan, description)
