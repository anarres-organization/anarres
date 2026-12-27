#!/usr/bin/env python3
"""Build one-specification proof tasks from pristine, built Vero proof-mode projects.

Exploratory development check (not claim-bearing). Usage:
    build_tasks.py BUILT_ROOT BENCHMARKS_DIR OUT_JSONL
BUILT_ROOT holds one built project per development repository. The manifest (not model-visible)
is read from the pinned source benchmark directory.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

BENCHES = {"arithmetic-v2": "Arithmetic", "verified-bitmasks": "VerifiedBitmasks", "primepy": "primepy", "piggybank-v2": "piggybank"}
IMPORT_RE = re.compile(r"^import\s+([A-Za-z0-9_.']+)\s*$", re.M)

SYSTEM = (
    "You are an expert Lean 4 proof engineer. The project uses Lean 4.29.1 with the core "
    "library and Std only (no Mathlib)."
)

TEMPLATE = """You are given a Lean 4 project translated from a real software repository. `canonical : RepoImpl` is the curator's reference implementation. It is NOT guaranteed correct: each specification is the ground truth.

Project files (all are frozen and already compiled):

{files}

Your task concerns exactly one specification, `{spec}`, in module `{module}`. Decide whether `canonical` satisfies it, then write ONE of these two theorems:

```lean
theorem {prove} : {spec} canonical := by
  <your proof>

theorem {disprove} : ¬ {spec} canonical := by
  <your proof>
```

A concrete counter-witness (for example `exact ⟨inputs, by decide⟩`) is enough for a disproof. Do not default to proving: read the specification and the implementation first.

Rules:
- The proof is checked by the Lean kernel. Only the axioms `propext`, `Classical.choice` and `Quot.sound`{trusted_note} may be used.
- Never write `sorry`, `admit`, `axiom`, `unsafe`, `native_decide`, `implemented_by` or `Classical.arbitrary`.
- You may add helper definitions or lemmas. They are placed immediately before the theorem.
- The proof file imports `{proof_imports}`. You may import other project modules shown above (not Proof or Test modules).
- Do not restate the theorem. Give only its proof body (the tactic block after `:= by`).

Answer format. End your answer with exactly these parts:

DECISION: prove   (or: DECISION: disprove)

```lean imports
-- extra `import` lines, or leave this block empty
```

```lean aux
-- helper lemmas or definitions, or leave this block empty
```

```lean proof
-- the tactic proof of the theorem you chose (the body after `:= by`)
```
"""


def closure(root: Path, starts: list[str]) -> list[str]:
    """Transitive project-local imports of the start files, excluding Proof and Test files."""
    seen: list[str] = []
    stack = list(starts)
    while stack:
        rel = stack.pop()
        if rel in seen:
            continue
        path = root / rel
        if not path.is_file():
            continue
        seen.append(rel)
        for mod in IMPORT_RE.findall(path.read_text(encoding="utf-8")):
            cand = mod.replace(".", "/") + ".lean"
            if "/Proof/" in cand or cand.endswith("Test.lean"):
                continue
            if (root / cand).is_file():
                stack.append(cand)
    return seen


def main() -> None:
    built, source, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    benches = dict(BENCHES)
    if len(sys.argv) > 4:  # optional panel JSON: build tasks for its repositories instead
        panel = json.loads(Path(sys.argv[4]).read_text())
        skip = set(sys.argv[5].split(",")) if len(sys.argv) > 5 else set()
        benches = {r["benchmark_id"]: r["directory"] for r in panel["repositories"] if r["benchmark_id"] not in skip}
    rows = []
    for bench_id in benches:
        root = built / bench_id.replace("/", "__")
        manifest = json.loads((source / benches[bench_id] / "manifest.json").read_text())
        trusted = manifest.get("trusted_axioms") or []
        for pkg in manifest["packages"]:
            for mod in pkg["modules"]:
                specs = [x if isinstance(x, str) else x["name"] for x in (mod.get("specs") or [])]
                if not specs:
                    continue
                proof_rel = f"{pkg['name']}/Proof/{mod['name']}.lean"
                if not (root / proof_rel).is_file():
                    raise SystemExit(f"missing proof stub {proof_rel}")
                starts = [mod["spec"]] + ([mod["impl"]] if mod.get("impl") else [])
                files = closure(root, starts)
                # own module's Spec and Impl last, nearest the question
                own = [f for f in starts if f in files]
                ordered = [f for f in files if f not in own][::-1] + own
                blocks = "\n\n".join(
                    f"File `{f}`:\n```lean\n{(root / f).read_text(encoding='utf-8')}\n```" for f in ordered
                )
                for spec in specs:
                    bare = spec[len("spec_"):] if spec.startswith("spec_") else spec
                    note = ""
                    if trusted:
                        note = (", plus the curator-trusted axioms declared in the project files ("
                                + ", ".join(f"`{t}`" for t in trusted) + ")")
                    prompt = TEMPLATE.format(
                        spec=spec, module=mod["name"], prove=f"prove_{bare}", disprove=f"disprove_{bare}",
                        trusted_note=note, files=blocks, proof_imports="`, `".join(
                            re.findall(r"^import\s+(\S+)", (root / proof_rel).read_text(), re.M)),
                    )
                    task_id = f"{bench_id}:{mod['name']}:{spec}"
                    rows.append({
                        "task_id": task_id, "benchmark_id": bench_id, "module": mod["name"],
                        "spec": spec, "bare": bare, "proof_file": proof_rel, "trusted_axioms": trusted,
                        "context_files": ordered, "system": SYSTEM, "prompt": prompt,
                        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                    })
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    by = {}
    for r in rows:
        by[r["benchmark_id"]] = by.get(r["benchmark_id"], 0) + 1
    print(len(rows), by, "max prompt chars", max(len(r["prompt"]) for r in rows))


if __name__ == "__main__":
    main()
