#!/usr/bin/env python3
"""Fast Lean check of one filled specification slot (exploratory; every pass is confirmed by the Vero grader).

Statuses (scored as failures unless noted):
  passed            compiles; the appended statement guard type-checks; the axiom report printed at the appended
                    command's own line lists only allowed axioms
  format_error      no DECISION or no proof block in the answer
  tainted           forbidden token, metaprogramming command, marker line, or unbalanced comment/string
  bad_import        the model imported a module that does not exist in the build or the toolchain
  compile_error     Lean reports an error in the checked file (includes a failed statement guard)
  axiom_violation   the target uses sorryAx or another disallowed axiom
  lean_timeout      the check exceeded its time limit (reported apart)
  lean_crash        Lean exited abnormally without a located error (reported apart)
  infra_error       the environment failed (never scored)
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import textwrap
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

STD = {"propext", "Classical.choice", "Quot.sound"}
FORBIDDEN_WORDS = [  # rejected anywhere in code (comments and strings are blanked first)
    "sorry", "admit", "axiom", "unsafe", "native_decide", "implemented_by", "Classical.arbitrary", "sorryAx",
    "addDecl", "skipKernelTC",
]
COMMANDS = [  # rejected in command position: they can rewrite syntax, scope, or what the checker reads
    "macro", "macro_rules", "syntax", "notation", "infix", "infixl", "infixr", "prefix", "postfix", "elab",
    "elab_rules", "declare_syntax_cat", "run_cmd", "run_meta", "run_elab", "variable", "include", "omit",
    "initialize", "builtin_initialize",
]
COMMAND_RE = re.compile(
    r"(?:^|\bin)\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|local|scoped|noncomputable|partial)\s+)*("
    + "|".join(COMMANDS) + r")(?![A-Za-z0-9_'.])", re.M)
ALLOWED_SET_OPTION = re.compile(r"set_option\s+(maxHeartbeats|maxRecDepth|synthInstance\.maxHeartbeats)\s+\d+")
FENCE = re.compile(r"```lean[ \t]+(imports|aux|proof)[^\n]*\n(.*?)```", re.S)
DECISION = re.compile(r"DECISION:\s*\**\s*(prove|disprove)\b", re.I)
CHECK_SLOTS = threading.BoundedSemaphore(int(os.environ.get("CHECK_CONCURRENCY", "32")))


def lex_code(text: str) -> tuple[str, str | None]:
    """Blank out string literals and (nested) comments. Returns (code, problem) where problem names an unbalanced
    construct. Char literals are left alone: they cannot hide keywords longer than one character."""
    out = []
    i, n, depth = 0, len(text), 0
    while i < n:
        c = text[i]
        if depth:
            if text.startswith("/-", i):
                depth += 1
                i += 2
            elif text.startswith("-/", i):
                depth -= 1
                i += 2
            else:
                out.append("\n" if c == "\n" else " ")
                i += 1
            continue
        if text.startswith("/-", i):
            depth = 1
            i += 2
            continue
        if text.startswith("-/", i):
            return "".join(out), "unbalanced_comment_close"
        if text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                return "".join(out), "unterminated_string"
            out.append(" " * (j + 1 - i))
            i = j + 1
            continue
        out.append(c)
        i += 1
    if depth:
        return "".join(out), "unbalanced_comment_open"
    return "".join(out), None


def parse_answer(content: str) -> dict:
    decisions = DECISION.findall(content or "")
    blocks: dict[str, str] = {}
    for kind, body in FENCE.findall(content or ""):
        blocks[kind] = body  # last occurrence wins
    if not decisions or "proof" not in blocks:
        return {"ok": False}
    return {"ok": True, "kind": decisions[-1].lower(), "aux": blocks.get("aux", ""), "proof": blocks["proof"],
            "imports": blocks.get("imports", "")}


def taint(text: str) -> str | None:
    if "!benchmark" in text:
        return "marker"
    code, problem = lex_code(text)
    if problem:
        return problem
    for word in FORBIDDEN_WORDS:
        if re.search(rf"(?<![A-Za-z0-9_.']){re.escape(word)}(?![A-Za-z0-9_'])", code):
            return word
    m = COMMAND_RE.search(code)
    if m:
        return m.group(1)
    if re.search(r"(?<![A-Za-z0-9_'])#[A-Za-z]", code):
        return "hash_command"
    for m in re.finditer(r"set_option\b[^\n]*", code):
        if not ALLOWED_SET_OPTION.match(m.group(0)):
            return "set_option"
    return None


@lru_cache(maxsize=None)
def toolchain_libdir(project: str) -> str:
    out = subprocess.run(["lake", "env", "lean", "--print-libdir"], cwd=project, capture_output=True, text=True,
                         timeout=120)
    return out.stdout.strip()


def check_imports(project: Path, text: str) -> tuple[str, str] | None:
    """Allow `open ...` lines and imports of built project modules (not Proof or Test) or toolchain modules.
    Returns (status, detail) for a rejected block, else None."""
    code, problem = lex_code(text)
    if problem:
        return ("tainted", problem)
    build = project / ".lake" / "build" / "lib" / "lean"
    libdir = Path(toolchain_libdir(str(project)))
    for line in code.splitlines():
        line = line.strip()
        if not line or line.startswith("open "):
            continue
        m = re.fullmatch(r"import\s+([A-Za-z0-9_.']+)", line)
        if not m:
            return ("tainted", f"bad import line: {line[:80]}")
        rel = m.group(1).replace(".", "/")
        if "/Proof/" in rel + "/" or rel.endswith("/Test") or rel == "Lean" or rel.startswith("Lean/"):
            return ("tainted", f"import not allowed: {m.group(1)}")
        if not ((build / f"{rel}.olean").is_file() or (libdir / f"{rel}.olean").is_file()):
            return ("bad_import", f"module not found: {m.group(1)}")
    return None


def fill(proof_text: str, thm: str, aux: str, body: str, imports: str = "") -> str:
    aux_re = re.compile(
        rf"(-- !benchmark @start proof_aux def={re.escape(thm)}\n)(.*?)(-- !benchmark @end proof_aux def={re.escape(thm)}\n)", re.S)
    proof_re = re.compile(
        rf"(-- !benchmark @start proof def={re.escape(thm)} [^\n]*\n)(.*?)(-- !benchmark @end proof def={re.escape(thm)}\n)", re.S)
    if len(aux_re.findall(proof_text)) != 1 or len(proof_re.findall(proof_text)) != 1:
        raise RuntimeError(f"slot for {thm} not found exactly once")
    aux_body = aux.rstrip("\n") + "\n" if aux.strip() else ""
    lines = textwrap.dedent(body.strip("\n")).splitlines()
    proof_body = "\n".join(("  " + ln) if ln.strip() else ln for ln in lines) + "\n"
    out = proof_text
    if imports.strip():
        imp_re = re.compile(r"(-- !benchmark @start imports\n)(.*?)(-- !benchmark @end imports\n)", re.S)
        if len(imp_re.findall(out)) != 1:
            raise RuntimeError("imports slot not found exactly once")
        out = imp_re.sub(lambda m: m.group(1) + imports.strip("\n") + "\n" + m.group(3), out)
    out = aux_re.sub(lambda m: m.group(1) + aux_body + m.group(3), out)
    out = proof_re.sub(lambda m: m.group(1) + proof_body + m.group(3), out)
    return out


def guard_lines(thm: str, spec: str, kind: str) -> list[str]:
    stmt = f"_root_.{spec} _root_.canonical" if kind == "prove" else f"¬ _root_.{spec} _root_.canonical"
    return [f"#print axioms _root_.{thm}", f"example : {stmt} := @_root_.{thm}"]


def run_lean(project: Path, path: Path, timeout: int) -> tuple[str, int | None, float]:
    start = time.time()
    with CHECK_SLOTS:
        proc = subprocess.Popen(["lake", "env", "lean", "--json", str(path)], cwd=project, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)  # lake and its lean child
            proc.communicate()
            return "", None, time.time() - start
    return out + "\n" + err, proc.returncode, time.time() - start


def check(project: Path, proof_rel: str, thm: str, aux: str, body: str, trusted: list[str],
          timeout: int = 300, imports: str = "", spec: str | None = None) -> dict:
    project = Path(project).resolve()
    kind = "prove" if thm.startswith("prove_") else "disprove"
    spec = spec or "spec_" + thm.split("_", 1)[1]
    t = taint(aux) or taint(body) or taint(imports) or taint(aux + "\n" + body)
    if t:
        return {"status": "tainted", "detail": t}
    bad = check_imports(project, imports)
    if bad:
        return {"status": bad[0], "detail": bad[1]}
    pristine = (project / proof_rel).read_text(encoding="utf-8")
    try:
        filled = fill(pristine, thm, aux, body, imports)
    except RuntimeError as error:
        return {"status": "infra_error", "detail": str(error)}
    work = project / ".checks"
    work.mkdir(exist_ok=True)
    path = work / f"{thm}-{uuid.uuid4().hex[:10]}.lean"
    base = filled.rstrip("\n") + "\n\n"
    print_line = base.count("\n") + 1  # 1-based line of the appended #print axioms
    path.write_text(base + "\n".join(guard_lines(thm, spec, kind)) + "\n", encoding="utf-8")
    try:
        out, rc, secs = run_lean(project, path, timeout)
    except OSError as error:
        return {"status": "infra_error", "detail": repr(error)}
    seconds = round(secs, 1)
    if rc is None:
        return {"status": "lean_timeout", "seconds": seconds, "file": path.name}
    msgs = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                msgs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    errors = [m for m in msgs if m.get("severity") == "error"]
    env_markers = ("object file", "unknown module prefix", "unknown package", "file not found")
    if any(any(k in m.get("data", "") for k in env_markers) for m in errors):
        # the model's imports were verified above, so a missing dependency here belongs to the environment
        return {"status": "infra_error", "detail": f"import environment failure: {errors[0].get('data', '')[:200]}",
                "file": path.name}
    if errors:
        e = errors[0]
        where = (e.get("pos") or {}).get("line")
        return {"status": "compile_error", "seconds": seconds, "file": path.name,
                "first_error": f"line {where}: {e.get('data', '')[:400]}", "guard_failed": where == print_line + 1}
    if rc != 0:
        if rc in (137, -9, 9):
            return {"status": "infra_error", "detail": f"lean killed (rc={rc})", "file": path.name}
        return {"status": "lean_crash", "detail": f"rc={rc}: {out[-300:]}", "file": path.name}
    reports = [m for m in msgs if (m.get("pos") or {}).get("line") == print_line
               and m.get("severity") == "information"]
    if len(reports) != 1:
        return {"status": "compile_error", "seconds": seconds, "file": path.name,
                "first_error": f"expected one axiom report at line {print_line}, found {len(reports)}"}
    data = reports[0].get("data", "")
    if "does not depend on any axioms" in data:
        axioms: list[str] = []
    else:
        m = re.search(r"depends on axioms: \[(.*?)\]", data, re.S)
        if not m:
            return {"status": "compile_error", "seconds": seconds, "file": path.name,
                    "first_error": f"unreadable axiom report: {data[:200]}"}
        axioms = [a.strip() for a in m.group(1).replace("\n", " ").split(",") if a.strip()]
    # The model cannot declare axioms (taint + no metaprogramming), so a trusted bare name can only resolve to the
    # project's own declaration; Vero's grader re-checks every pass independently.
    disallowed = [a for a in axioms if a not in STD and a not in set(trusted) and a.split(".")[-1] not in set(trusted)]
    if disallowed:
        return {"status": "axiom_violation", "axioms": axioms, "bad": disallowed, "seconds": seconds, "file": path.name}
    return {"status": "passed", "axioms": axioms, "seconds": seconds, "file": path.name}
