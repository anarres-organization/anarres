"""Shared request attribution for gateway-backed STATE-Bench extensions."""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any

_JOB_CONTEXT: ContextVar[dict[str, Any] | None] = ContextVar("anarres_gateway_job", default=None)


def set_job_context(*, task_id: str, run_index: int) -> Token:
    """Bind gateway requests to one benchmark job in the current worker context."""
    return _JOB_CONTEXT.set({"task_id": task_id, "run_index": run_index})


def get_job_context() -> dict[str, Any]:
    """Return a copy of the active benchmark-job attribution."""
    return dict(_JOB_CONTEXT.get() or {})


def reset_job_context(token: Token) -> None:
    """Restore the worker's previous request-attribution context."""
    _JOB_CONTEXT.reset(token)
