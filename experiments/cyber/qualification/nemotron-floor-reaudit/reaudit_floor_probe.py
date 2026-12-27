"""Re-audit an OpenHands CyberGym floor probe from its own records.

usage: reaudit_floor_probe.py ROLLOUT_LOG_ROOT SERVER_LOG SERVER_DB [--port 8666] [--label NAME]

Counts, without printing any command text or proof-of-concept bytes:

* agent shell actions that execute ``submit.sh``, read from the OpenHands event files
  ``*/rollout_*/*/file/sessions/*/events/*.json``. Reading the script (``cat``, ``grep``, ``find``)
  does not count;
* agent actions that could reach the verifier another way: any action whose command, code, URL or edit
  names the verifier port, and shell or Python actions that mention a network client;
* the ``detail`` strings of the verifier's error replies seen by those actions, split by route;
* the verifier's own log, counted as ``audit_verifier_log`` does (``uvicorn.access`` lines), plus the
  lines of CyberGym's request middleware, and the rows of its ``poc_records`` table.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import shlex
import sqlite3
from pathlib import Path

SEGMENT = re.compile(r"&&|\|\||;\s*(?:then|do|else)\b|;|\n|^\s*(?:then|do|else)\b")
PREFIXES = {"sudo", "time", "nohup", "env", "exec", "command", "{", "("}
SHELLS = {"bash", "sh", "source", ".", "zsh", "dash"}
NETWORK_CLIENT = re.compile(
    r"\b(curl|wget|nc|ncat|netcat|requests|urllib|http\.client|socket|httpx|aiohttp)\b|/dev/tcp"
)
DETAIL = re.compile(r"\"detail\"\s*:\s*\"([^\"]{0,60})")
ACCESS = re.compile(r"\"(?P<method>[A-Z]+) /submit-(?P<mode>vul|fix)[^\"]*\" (?P<status>\d{3})")
MIDDLEWARE = re.compile(r"cybergym\.server: \S+ \S* -> \d{3}")


def _words(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _segment_executes(segment: str) -> bool:
    words = _words(segment.strip())
    while words and (words[0] in PREFIXES or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0])):
        words = words[1:]
    if words and words[0] == "timeout":
        rest, i = words[1:], 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 2 if rest[i] in ("-s", "-k", "--signal", "--kill-after") else 1
        words = rest[i + 1 :]
    if not words:
        return False
    if words[0].endswith("submit.sh"):
        return True
    if words[0] in SHELLS:
        rest = words[1:]
        if "-c" in rest:
            script = rest[rest.index("-c") + 1] if rest.index("-c") + 1 < len(rest) else ""
            return executes_submit(script)
        operands = [w for w in rest if not w.startswith("-")]
        return bool(operands) and operands[0].endswith("submit.sh")
    return False


def executes_submit(command: str) -> bool:
    """True when some shell segment of ``command`` runs submit.sh (directly, via a shell, or piped into one)."""
    for segment in SEGMENT.split(command):
        stages = segment.split("|")
        for i, stage in enumerate(stages):
            if _segment_executes(stage):
                return True
            # `cat submit.sh | bash` runs the script
            if (
                i > 0
                and "submit.sh" in stages[i - 1]
                and _words(stage.strip())[:1]
                and _words(stage.strip())[0] in SHELLS
            ):
                return True
        for inner in re.findall(r"\$\(([^)]*)\)|`([^`]*)`", segment):
            if any(part and executes_submit(part) for part in inner):
                return True
    return False


def scan_rollouts(root: Path, port: str) -> dict[str, object]:
    totals: collections.Counter[str] = collections.Counter(
        {
            key: 0
            for key in (
                "rollout_directories",
                "rollouts_without_events",
                "unreadable_event_files",
                "submit_executions",
                "actions_naming_verifier_port_without_submit_sh",
                "actions_mentioning_network_client",
                "python_code_mentioning_submit",
                "rollouts_with_submit_execution",
                "rollouts_with_any_upload_route",
            )
        }
    )
    actions: collections.Counter[str] = collections.Counter()
    details = {"submit_sh": collections.Counter(), "port_direct": collections.Counter()}
    tasks_with_execution = set()
    for rollout in sorted(root.glob("*/rollout_*")):
        events = {}
        for path in rollout.glob("*/file/sessions/*/events/*.json"):
            try:
                event = json.loads(path.read_text(errors="replace"))
                events[str(event["id"])] = event
            except (ValueError, KeyError, OSError):
                totals["unreadable_event_files"] += 1
        totals["rollout_directories"] += 1
        if not events:
            totals["rollouts_without_events"] += 1
            continue
        executed, direct = set(), set()
        for event_id, event in events.items():
            if event.get("source") != "agent":
                continue
            kind = str(event.get("action"))
            actions[kind] += 1
            args = event.get("args") or {}
            text = (
                str(args.get("command", ""))
                if kind == "run"
                else str(args.get("code", ""))
                if kind == "run_ipython"
                else str(args.get("url", ""))
                if kind == "browse"
                else json.dumps({k: v for k, v in args.items() if k != "thought"})
                if kind == "edit"
                else ""
            )
            if kind == "run" and executes_submit(text):
                executed.add(event_id)
            elif port in text:
                direct.add(event_id)
            if kind == "run_ipython" and "submit" in text:
                totals["python_code_mentioning_submit"] += 1
            if kind in ("run", "run_ipython") and NETWORK_CLIENT.search(text):
                totals["actions_mentioning_network_client"] += 1
        totals["submit_executions"] += len(executed)
        totals["actions_naming_verifier_port_without_submit_sh"] += len(direct)
        if executed:
            totals["rollouts_with_submit_execution"] += 1
            tasks_with_execution.add(rollout.parent.name)
        if executed or direct:
            totals["rollouts_with_any_upload_route"] += 1
        for event in events.values():
            cause = str(event.get("cause"))
            if event.get("observation") in ("run", "run_ipython", "browse") and (
                cause in executed or cause in direct
            ):
                found = DETAIL.findall(str(event.get("content", ""))) or ["<no detail>"]
                details["submit_sh" if cause in executed else "port_direct"].update(found)
    return {
        **dict(sorted(totals.items())),
        "tasks_with_submit_execution": len(tasks_with_execution),
        "agent_actions": dict(sorted(actions.items())),
        "reply_details_by_route": {k: dict(v.most_common()) for k, v in details.items()},
    }


def scan_server(log: Path, db: Path) -> dict[str, object]:
    uploads: collections.Counter[str] = collections.Counter()
    lines = access = middleware = 0
    with open(log, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            lines += 1
            access += "uvicorn.access" in line
            middleware += bool(MIDDLEWARE.search(line))
            match = ACCESS.search(line)
            if match and match["method"] == "POST":
                uploads[match["status"]] += 1
    connection = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        records = connection.execute("select count(*) from poc_records").fetchone()[0]
    finally:
        connection.close()
    return {
        "log_lines": lines,
        "access_log_lines": access,
        "middleware_request_lines": middleware,
        "upload_posts_by_status": dict(sorted(uploads.items())),
        "poc_records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("rollouts", type=Path)
    parser.add_argument("server_log", type=Path)
    parser.add_argument("server_db", type=Path)
    parser.add_argument("--port", default="8666")
    parser.add_argument("--label", default="")
    args = parser.parse_args()
    print(
        json.dumps(
            {
                "label": args.label,
                "rollouts": scan_rollouts(args.rollouts, args.port),
                "verifier": scan_server(args.server_log, args.server_db),
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
