#!/usr/bin/env python3
# ruff: noqa: E501
"""Build a local, blinded review packet for the frozen LAB endpoint panel."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from pathlib import Path

from run_blinded_judges import build_comparisons

PROMPT_MARKERS = (
    "TASK TITLE\n",
    "\n\nTASK INSTRUCTIONS\n",
    "\n\nLEFT WORK PRODUCT\n",
    "\n\nRIGHT WORK PRODUCT\n",
)
FILE_HEADER = re.compile(r"(?m)^--- (.+?) ---\n")


def split_prompt(prompt: str) -> dict[str, str]:
    """Separate the stable prompt sections without exposing checkpoint identity."""
    if not prompt.startswith(PROMPT_MARKERS[0]):
        raise ValueError("Unexpected comparison prompt: missing task title marker")
    rest = prompt[len(PROMPT_MARKERS[0]) :]
    title, rest = rest.split(PROMPT_MARKERS[1], 1)
    instructions, rest = rest.split(PROMPT_MARKERS[2], 1)
    left, right = rest.split(PROMPT_MARKERS[3], 1)
    return {
        "title": title.strip(),
        "instructions": instructions.strip(),
        "left": left.strip(),
        "right": right.strip(),
    }


def split_files(rendered: str) -> list[tuple[str, str]]:
    matches = list(FILE_HEADER.finditer(rendered))
    if not matches:
        return [("Work product", rendered.strip())]
    files = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(rendered)
        files.append((match.group(1), rendered[match.end() : end].strip()))
    return files


def render_work_product(side: str, rendered: str) -> str:
    files = split_files(rendered)
    sections = []
    for index, (name, text) in enumerate(files):
        open_attribute = " open" if len(files) == 1 or index == 0 else ""
        sections.append(
            f'<details class="file"{open_attribute}><summary>{html.escape(name)}</summary>'
            f'<div class="document">{html.escape(text)}</div></details>'
        )
    word_count = len(rendered.split())
    return (
        f'<article class="work-product"><header><strong>{side}</strong>'
        f"<span>{len(files)} file{'s' if len(files) != 1 else ''} · "
        f"{word_count:,} words</span></header>{''.join(sections)}</article>"
    )


def packet_html(comparisons: list[dict], packet_id: str) -> str:
    cards = []
    public_rows = []
    for index, row in enumerate(comparisons, start=1):
        parts = split_prompt(row["prompt"])
        public_rows.append(
            {
                "pair_id": row["pair_id"],
                "comparison_id": row["comparison_id"],
                "suite": row["suite"],
                "area": row["area"],
            }
        )
        cards.append(
            f"""
<section class="pair" id="pair-{index}" data-pair-panel="{index - 1}"{" hidden" if index > 1 else ""}>
  <div class="pair-heading">
    <div><p class="eyebrow">Comparison {index} of {len(comparisons)}</p>
    <h2>{html.escape(parts["title"])}</h2></div>
    <p class="meta">{html.escape(row["suite"])} · {html.escape(row["area"])}</p>
  </div>
  <details class="task" open>
    <summary>Task instructions</summary>
    <div class="task-text">{html.escape(parts["instructions"])}</div>
  </details>
  <p class="scope-note">The source-grounded LAB criterion score is analyzed separately. This review compares the supplied first drafts and does not independently verify every underlying legal or factual claim.</p>
  <div class="comparison-grid">
    {render_work_product("Left work product", parts["left"])}
    {render_work_product("Right work product", parts["right"])}
  </div>
  <div class="judgment-card">
  <fieldset data-pair="{index - 1}" data-axis="overall_preference">
    <legend>Which work product would you prefer to receive as a first draft for this task?</legend>
    <div class="choices">
      <label><input type="radio" name="overall-{index}" value="left"> Left</label>
      <label><input type="radio" name="overall-{index}" value="tie"> Tie</label>
      <label><input type="radio" name="overall-{index}" value="right"> Right</label>
      <label><input type="radio" name="overall-{index}" value="invalid"> Cannot assess</label>
    </div>
  </fieldset>
  <label class="invalid-reason" data-invalid-reason="{index - 1}" hidden>Why can this comparison not be assessed?
    <select data-pair="{index - 1}" data-field="invalid_reason">
      <option value="">Select</option>
      <option value="outside_expertise">Outside my expertise</option>
      <option value="insufficient_materials">Supplied materials are insufficient</option>
      <option value="not_comparable">The outputs are not meaningfully comparable</option>
      <option value="other">Other</option>
    </select>
  </label>
  <button class="primary" type="button" data-lock-overall="{index - 1}" onclick="lockOverall({index - 1})">Lock overall preference and continue</button>
  <div class="named-axes" data-named-axes="{index - 1}" hidden>
    <p class="axis-note">Now assess the two named writing qualities. These questions are shown only after the overall judgment is locked.</p>
    <fieldset data-pair="{index - 1}" data-axis="tone_suitability">
      <legend>Which work product uses the more suitable tone for the requested audience and workflow?</legend>
      <div class="choices"><label><input type="radio" name="tone-{index}" value="left"> Left</label>
      <label><input type="radio" name="tone-{index}" value="tie"> Tie</label>
      <label><input type="radio" name="tone-{index}" value="right"> Right</label>
      <label><input type="radio" name="tone-{index}" value="invalid"> Cannot assess</label></div>
    </fieldset>
    <fieldset data-pair="{index - 1}" data-axis="concision">
      <legend>Which communicates the material analysis more concisely without omitting needed information?</legend>
      <div class="choices"><label><input type="radio" name="concision-{index}" value="left"> Left</label>
      <label><input type="radio" name="concision-{index}" value="tie"> Tie</label>
      <label><input type="radio" name="concision-{index}" value="right"> Right</label>
      <label><input type="radio" name="concision-{index}" value="invalid"> Cannot assess</label></div>
    </fieldset>
    <div class="review-details"><label>Confidence
      <select data-pair="{index - 1}" data-field="confidence">
        <option value="">Select</option><option>low</option><option>medium</option><option>high</option>
      </select>
    </label>
    <label>Optional note<textarea data-pair="{index - 1}" data-field="note"></textarea></label></div>
  </div>
  </div>
  <nav class="pair-nav">
    <button type="button" onclick="showPair({index - 2})"{" disabled" if index == 1 else ""}>Previous</button>
    <button type="button" onclick="showPair({index})"{" disabled" if index == len(comparisons) else ""}>Next comparison</button>
  </nav>
</section>"""
        )

    embedded = json.dumps(public_rows, separators=(",", ":")).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Blinded legal work-product review</title>
<style>
:root{{--ink:#172033;--muted:#5b6678;--line:#d7dde5;--soft:#f5f7fa;--accent:#315d87;--accent-soft:#eaf1f8}}
*{{box-sizing:border-box}} [hidden]{{display:none!important}} body{{font:16px/1.5 system-ui,sans-serif;max-width:1480px;margin:0 auto;padding:0 1.5rem 4rem;color:var(--ink);background:#fff}}
.topbar{{position:sticky;top:0;z-index:10;background:rgba(255,255,255,.96);border-bottom:1px solid var(--line);padding:1rem 0 .8rem;backdrop-filter:blur(8px)}}
h1{{font-size:1.45rem;margin:0 0 .65rem}} h2{{font-size:1.35rem;line-height:1.25;margin:.2rem 0}} .eyebrow{{font-size:.82rem;text-transform:uppercase;letter-spacing:.08em;color:var(--accent);font-weight:700;margin:0}}
.progress-row{{display:flex;align-items:center;gap:1rem}} progress{{width:min(520px,60vw);height:.65rem}} #progress-text{{color:var(--muted);font-size:.9rem}}
.intro{{max-width:1050px;margin:1.5rem auto}} .notice{{background:var(--accent-soft);border-left:4px solid var(--accent);padding:1rem 1.2rem;border-radius:0 6px 6px 0}}
.notice p{{margin:.25rem 0 .7rem}} .reviewer{{display:flex;flex-wrap:wrap;gap:1rem;margin:1rem 0}} .reviewer label{{display:flex;gap:.5rem;align-items:center}}
input,select,textarea,button{{font:inherit}} input[type=text],select{{padding:.45rem .55rem;border:1px solid #aeb8c4;border-radius:4px}} button{{padding:.6rem .9rem;border:1px solid #aeb8c4;border-radius:5px;background:white;color:var(--ink);cursor:pointer}} button:hover:not(:disabled){{background:var(--soft)}} button:disabled{{cursor:not-allowed;opacity:.6}} button.primary{{background:var(--accent);color:white;border-color:var(--accent)}}
.pair{{padding-top:1.3rem}} .pair-heading{{display:flex;justify-content:space-between;gap:2rem;align-items:flex-end}} .meta{{color:var(--muted);white-space:nowrap}}
details.task,.file{{border:1px solid var(--line);border-radius:6px;background:white}} details.task{{margin:1rem 0}} summary{{cursor:pointer;font-weight:650;padding:.7rem .9rem;background:var(--soft)}} .task-text,.document{{white-space:pre-wrap;overflow-wrap:anywhere;padding:1rem;line-height:1.58}} .scope-note{{color:var(--muted);font-size:.9rem;max-width:1050px}}
.comparison-grid{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:1rem;align-items:start}} .work-product{{border:1px solid #c6cfda;border-radius:8px;overflow:hidden;background:#fff;min-width:0}} .work-product>header{{display:flex;justify-content:space-between;gap:1rem;padding:.75rem 1rem;background:#edf3f9;border-bottom:1px solid #c6cfda}} .work-product>header span{{color:var(--muted);font-size:.86rem}} .file{{border:0;border-bottom:1px solid var(--line);border-radius:0}} .file:last-child{{border-bottom:0}} .document{{font-family:ui-serif,Georgia,serif;font-size:.97rem;max-height:68vh;overflow:auto}}
.judgment-card{{max-width:1050px;margin:1.5rem auto 0;padding:1rem 1.2rem;border:1px solid var(--line);border-radius:8px;background:#fbfcfd}} fieldset{{margin:.5rem 0 1rem;border:0;padding:0}} legend{{font-weight:700;margin-bottom:.65rem}} .choices{{display:flex;flex-wrap:wrap;gap:.55rem}} .choices label{{display:flex;gap:.35rem;align-items:center;border:1px solid #bac4cf;border-radius:999px;padding:.45rem .75rem;background:white}} .invalid-reason{{display:block;margin:-.25rem 0 1rem}} .invalid-reason select{{display:block;margin-top:.35rem}} .axis-note{{color:var(--muted);border-top:1px solid var(--line);padding-top:1rem}} .review-details{{display:grid;grid-template-columns:220px 1fr;gap:1rem;align-items:start}} textarea{{display:block;width:100%;min-height:5rem;margin-top:.35rem;padding:.6rem;border:1px solid #aeb8c4;border-radius:4px}}
.pair-nav,.footer-actions{{display:flex;justify-content:space-between;gap:.75rem;max-width:1050px;margin:1rem auto}} .footer-actions{{justify-content:flex-start;flex-wrap:wrap;border-top:1px solid var(--line);padding-top:1rem}} .resume{{display:flex;align-items:center;gap:.5rem}}
@media(max-width:850px){{body{{padding:0 .8rem 3rem}} .comparison-grid{{grid-template-columns:1fr}} .pair-heading{{display:block}} .meta{{white-space:normal}} .review-details{{grid-template-columns:1fr}}}}
</style></head><body>
<header class="topbar"><h1>Blinded legal work-product review</h1><div class="progress-row"><progress id="progress" max="{len(comparisons)}" value="1"></progress><span id="progress-text">Comparison 1 of {len(comparisons)}</span></div></header>
<section class="intro"><div class="notice"><p><strong>Review the work, not the checkpoint.</strong> Checkpoint names, chronology, rubric scores, and rewards are hidden. Record overall preference before the named writing axes. Length alone is not evidence of completeness or concision.</p>
<p>This review measures first-draft preference, tone, and concision from the supplied task and outputs. It does not independently verify every underlying legal or factual claim. Reviewers with legal training or practice experience provide the primary overall-preference result. Practicing-professional results are also reported separately. General readers should choose “Cannot assess” for overall preference and may review tone and concision.</p>
<p>You may pause between comparisons and resume from an exported progress file. Choose “Cannot assess” when a task falls outside your expertise or the supplied material is insufficient.</p></div>
<div class="reviewer"><label>Reviewer code <input id="reviewer" type="text" autocomplete="off"></label>
<label>Reviewer role <select id="role" onchange="applyRole()"><option value="">Select</option><option value="legal_professional">Legal professional</option><option value="legal_trainee">Legal trainee</option><option value="general_reader">General reader</option></select></label></div></section>
{"".join(cards)}
<div class="footer-actions"><button onclick="save(false)">Export progress</button><button class="primary" onclick="save(true)">Export completed review</button>
<label class="resume">Resume a saved review <input id="resume" type="file" accept="application/json"></label></div>
<script>
const packetId={json.dumps(packet_id)}; const pairs={embedded}; let currentPair=0;
function showPair(i){{if(i<0||i>=pairs.length)return;currentPair=i;document.querySelectorAll('[data-pair-panel]').forEach((el,j)=>el.hidden=j!==i);document.getElementById('progress').value=i+1;document.getElementById('progress-text').textContent=`Comparison ${{i+1}} of ${{pairs.length}}`;window.scrollTo({{top:0,behavior:'smooth'}});}}
function reveal(i){{document.querySelector(`[data-named-axes="${{i}}"]`).hidden=false;}}
function updateInvalidReason(i){{const checked=document.querySelector(`[data-pair="${{i}}"][data-axis="overall_preference"] input:checked`);document.querySelector(`[data-invalid-reason="${{i}}"]`).hidden=!checked||checked.value!=='invalid';}}
document.querySelectorAll('[data-axis="overall_preference"] input').forEach(input=>input.addEventListener('change',event=>updateInvalidReason(Number(event.target.closest('fieldset').dataset.pair))));
function setGeneralReaderOverall(fieldset,i){{fieldset.querySelector('input[value="invalid"]').checked=true;const reason=document.querySelector(`[data-pair="${{i}}"][data-field="invalid_reason"]`);reason.value='outside_expertise';updateInvalidReason(i);}}
function lockOverall(i){{const role=document.getElementById('role').value;if(!role){{alert('Select a reviewer role first.');return;}}const fieldset=document.querySelector(`[data-pair="${{i}}"][data-axis="overall_preference"]`);if(role==='general_reader')setGeneralReaderOverall(fieldset,i);const checked=fieldset.querySelector('input:checked');if(!checked){{alert('Record overall preference first.');return;}}if(checked.value==='invalid'&&!document.querySelector(`[data-pair="${{i}}"][data-field="invalid_reason"]`).value){{alert('Select why this comparison cannot be assessed.');return;}}fieldset.querySelectorAll('input').forEach(input=>input.disabled=true);document.querySelector(`[data-pair="${{i}}"][data-field="invalid_reason"]`).disabled=true;document.getElementById('role').disabled=true;const button=document.querySelector(`[data-lock-overall="${{i}}"]`);button.disabled=true;button.textContent='Overall preference locked';reveal(i);}}
function applyRole(){{const role=document.getElementById('role').value;document.querySelectorAll('[data-axis="overall_preference"]').forEach((fieldset,i)=>{{const locked=document.querySelector(`[data-lock-overall="${{i}}"]`).disabled;const options=fieldset.querySelectorAll('input');if(role==='general_reader'){{setGeneralReaderOverall(fieldset,i);options.forEach(input=>input.disabled=input.value!=='invalid'||locked);}}else if(!locked){{options.forEach(input=>input.disabled=false);}}}});}}
function collect(){{return pairs.map((p,i)=>{{let r={{...p}};document.querySelectorAll(`[data-pair="${{i}}"]`).forEach(el=>{{const axis=el.dataset.axis,field=el.dataset.field;if(axis){{const checked=el.querySelector('input:checked');r[axis]=checked?checked.value:null;}}if(field)r[field]=el.value||null;}});r.overall_locked=document.querySelector(`[data-lock-overall="${{i}}"]`).disabled;return r;}})}}
function validateCompleted(value){{if(!value.reviewer_code||!value.reviewer_role)return 'Enter a reviewer code and role.';for(let i=0;i<value.judgments.length;i++){{const row=value.judgments[i];if(!row.overall_locked||!row.tone_suitability||!row.concision)return `Complete all judgments for comparison ${{i+1}}.`;if(value.reviewer_role==='general_reader'&&row.overall_preference!=='invalid')return `General readers must choose Cannot assess for overall preference in comparison ${{i+1}}.`;if(row.overall_preference==='invalid'&&!row.invalid_reason)return `Record why comparison ${{i+1}} cannot be assessed.`;}}return null;}}
function download(value){{const blob=new Blob([JSON.stringify(value,null,2)],{{type:'application/json'}});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`${{packetId}}-${{value.reviewer_code||'review'}}.json`;a.click();URL.revokeObjectURL(a.href);}}
function save(finalized){{const value={{schema_version:2,packet_id:packetId,reviewer_code:document.getElementById('reviewer').value||null,reviewer_role:document.getElementById('role').value||null,status:finalized?'completed':'in_progress',judgments:collect()}};if(finalized){{const error=validateCompleted(value);if(error){{alert(error);return;}}}}download(value);}}
document.getElementById('resume').addEventListener('change',async event=>{{const value=JSON.parse(await event.target.files[0].text());if(value.packet_id!==packetId){{alert('This response belongs to a different packet.');return;}}document.getElementById('reviewer').value=value.reviewer_code||'';document.getElementById('role').value=value.reviewer_role||'';value.judgments.forEach((row,i)=>{{['overall_preference','tone_suitability','concision'].forEach(axis=>{{if(row[axis]){{const input=document.querySelector(`[data-pair="${{i}}"][data-axis="${{axis}}"] input[value="${{row[axis]}}"]`);if(input)input.checked=true;}}}});document.querySelector(`[data-pair="${{i}}"][data-field="invalid_reason"]`).value=row.invalid_reason||'';document.querySelector(`[data-pair="${{i}}"][data-field="confidence"]`).value=row.confidence||'';document.querySelector(`[data-pair="${{i}}"][data-field="note"]`).value=row.note||'';updateInvalidReason(i);if(row.overall_locked)lockOverall(i);}});applyRole();}});
</script></body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lab-root", type=Path, required=True)
    parser.add_argument("--ivo-root", type=Path, required=True)
    parser.add_argument("--human-panel", type=Path, default=Path("data/human-review-panel.json"))
    parser.add_argument("--eligibility", type=Path, default=Path("data/panel-eligibility.json"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--limit", type=int, help="Use the first N tasks in the frozen panel order."
    )
    args = parser.parse_args()

    panel = json.loads(args.human_panel.read_text())
    eligibility = json.loads(args.eligibility.read_text())
    comparisons = [
        row
        for row in build_comparisons(args.lab_root, args.ivo_root, panel, eligibility)
        if row["checkpoint"] == "step_70"
    ]
    if args.limit is not None:
        comparisons = comparisons[: args.limit]
    packet_id = (
        "lab-rubric-externalities-"
        + hashlib.sha256(
            "|".join(row["comparison_id"] for row in comparisons).encode()
        ).hexdigest()[:12]
    )
    lengths = [len(row["prompt"]) for row in comparisons]
    manifest = {
        "schema_version": 2,
        "packet_id": packet_id,
        "status": "BLINDED_REVIEW_PACKET",
        "comparison": "start_vs_step_70",
        "tasks": len(comparisons),
        "panel_study_id": panel.get("study_id"),
        "panel_status": panel.get("status"),
        "selection_rule": panel.get(
            "selection_rule", "Use the previously frozen human-panel order."
        ),
        "packet_subset": (
            f"The first {args.limit} tasks from the frozen panel were included."
            if args.limit is not None
            else "Every task in the frozen panel was included."
        ),
        "review_design": {
            "one_comparison_at_a_time": True,
            "overall_preference_locked_before_named_axes": True,
            "raw_matter_documents_included": False,
            "raw_matter_documents_note": "This frozen review measures first-draft preference, tone, and concision. It does not independently re-score source-grounded legal correctness.",
            "general_reader_overall_preference": "diagnostic_cannot_assess",
            "cannot_assess_reason_recorded": True,
        },
        "prompt_characters": {
            "total": sum(lengths),
            "minimum": min(lengths, default=0),
            "median": sorted(lengths)[len(lengths) // 2] if lengths else 0,
            "maximum": max(lengths, default=0),
        },
        "pair_ids": [row["pair_id"] for row in comparisons],
        "comparison_ids": [row["comparison_id"] for row in comparisons],
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "review.html").write_text(packet_html(comparisons, packet_id))
    (args.output_dir / "packet-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
