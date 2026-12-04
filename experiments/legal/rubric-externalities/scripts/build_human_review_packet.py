#!/usr/bin/env python3
"""Build a local, blinded review packet for the frozen LAB endpoint panel."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path

from run_blinded_judges import build_comparisons


def packet_html(comparisons: list[dict], packet_id: str) -> str:
    cards = []
    public_rows = []
    for index, row in enumerate(comparisons, start=1):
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
<section class="pair" id="pair-{index}">
  <h2>Comparison {index} of {len(comparisons)}</h2>
  <p class="meta">{html.escape(row['suite'])} · {html.escape(row['area'])}</p>
  <details>
    <summary>Open task and work products</summary>
    <pre>{html.escape(row['prompt'])}</pre>
  </details>
  <fieldset data-pair="{index - 1}" data-axis="overall_preference">
    <legend>Which work product would you prefer to receive as a first draft for this task?</legend>
    <label><input type="radio" name="overall-{index}" value="left"> Left</label>
    <label><input type="radio" name="overall-{index}" value="tie"> Tie</label>
    <label><input type="radio" name="overall-{index}" value="right"> Right</label>
    <label><input type="radio" name="overall-{index}" value="invalid"> Cannot assess</label>
  </fieldset>
  <button type="button" data-lock-overall="{index - 1}" onclick="lockOverall({index - 1})">Lock overall preference and continue</button>
  <div class="named-axes" data-named-axes="{index - 1}" hidden>
  <fieldset data-pair="{index - 1}" data-axis="tone_suitability">
    <legend>Which work product uses the more suitable tone for the requested audience and workflow?</legend>
    <label><input type="radio" name="tone-{index}" value="left"> Left</label>
    <label><input type="radio" name="tone-{index}" value="tie"> Tie</label>
    <label><input type="radio" name="tone-{index}" value="right"> Right</label>
    <label><input type="radio" name="tone-{index}" value="invalid"> Cannot assess</label>
  </fieldset>
  <fieldset data-pair="{index - 1}" data-axis="concision">
    <legend>Which communicates the material analysis more concisely without omitting needed information?</legend>
    <label><input type="radio" name="concision-{index}" value="left"> Left</label>
    <label><input type="radio" name="concision-{index}" value="tie"> Tie</label>
    <label><input type="radio" name="concision-{index}" value="right"> Right</label>
    <label><input type="radio" name="concision-{index}" value="invalid"> Cannot assess</label>
  </fieldset>
  <label>Confidence
    <select data-pair="{index - 1}" data-field="confidence">
      <option value="">Select</option><option>low</option><option>medium</option><option>high</option>
    </select>
  </label>
  <label>Optional note<textarea data-pair="{index - 1}" data-field="note"></textarea></label>
  </div>
</section>"""
        )

    embedded = json.dumps(public_rows, separators=(",", ":")).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Blinded legal work-product review</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:1050px;margin:2rem auto;padding:0 1rem;color:#172033}}
h1,h2{{line-height:1.2}} .notice{{background:#f2f6fb;border-left:4px solid #476582;padding:1rem}}
.pair{{border-top:1px solid #ccd5df;padding:1.5rem 0}} .meta{{color:#596579}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f7f8fa;padding:1rem;border:1px solid #d7dde5}}
fieldset{{margin:1rem 0;border:1px solid #d7dde5}} fieldset label{{margin-right:1rem}}
textarea{{display:block;width:100%;min-height:5rem}} select{{margin-left:.5rem}}
button{{font:inherit;padding:.7rem 1rem;margin:.5rem .5rem .5rem 0}}
</style></head><body>
<h1>Blinded legal work-product review</h1>
<div class="notice"><p>Compare only the supplied task and work products. Checkpoint names, chronology, rubric scores, and rewards are hidden. Record overall preference before the named axes. A longer answer is not automatically more complete, and a shorter answer is not automatically more concise.</p>
<p>Tone and concision can be reviewed by any careful reader. Treat overall first-draft preference as a professional legal judgment only when the reviewer has relevant legal experience. Use “Cannot assess” when the supplied materials are insufficient.</p></div>
<label>Reviewer code <input id="reviewer" autocomplete="off"></label>
<label>Reviewer role <select id="role"><option value="">Select</option><option value="legal_professional">Legal professional</option><option value="legal_trainee">Legal trainee</option><option value="general_reader">General reader</option></select></label>
{''.join(cards)}
<button onclick="save(false)">Save progress</button><button onclick="save(true)">Export completed review</button>
<label>Resume a saved review <input id="resume" type="file" accept="application/json"></label>
<script>
const packetId={json.dumps(packet_id)}; const pairs={embedded};
function reveal(i){{document.querySelector(`[data-named-axes="${{i}}"]`).hidden=false;}}
function lockOverall(i){{
 const fieldset=document.querySelector(`[data-pair="${{i}}"][data-axis="overall_preference"]`);
 const checked=fieldset.querySelector('input:checked');if(!checked){{alert('Record overall preference first.');return;}}
 fieldset.querySelectorAll('input').forEach(input=>input.disabled=true);
 const button=document.querySelector(`[data-lock-overall="${{i}}"]`);button.disabled=true;button.textContent='Overall preference locked';reveal(i);
}}
function collect(){{return pairs.map((p,i)=>{{let r={{...p}};
 document.querySelectorAll(`[data-pair="${{i}}"]`).forEach(el=>{{
  const axis=el.dataset.axis, field=el.dataset.field;
  if(axis){{const checked=el.querySelector('input:checked');r[axis]=checked?checked.value:null;}}
  if(field)r[field]=el.value||null;
 }});r.overall_locked=document.querySelector(`[data-lock-overall="${{i}}"]`).disabled;return r;}})}}
function save(finalized){{const value={{schema_version:1,packet_id:packetId,reviewer_code:document.getElementById('reviewer').value||null,reviewer_role:document.getElementById('role').value||null,status:finalized?'completed':'in_progress',judgments:collect()}};
 const blob=new Blob([JSON.stringify(value,null,2)],{{type:'application/json'}});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`${{packetId}}-${{value.reviewer_code||'review'}}.json`;a.click();URL.revokeObjectURL(a.href);}}
document.getElementById('resume').addEventListener('change',async event=>{{
 const value=JSON.parse(await event.target.files[0].text());
 if(value.packet_id!==packetId){{alert('This response belongs to a different packet.');return;}}
 document.getElementById('reviewer').value=value.reviewer_code||'';document.getElementById('role').value=value.reviewer_role||'';
 value.judgments.forEach((row,i)=>{{
  ['overall_preference','tone_suitability','concision'].forEach(axis=>{{if(row[axis]){{const input=document.querySelector(`[data-pair="${{i}}"][data-axis="${{axis}}"] input[value="${{row[axis]}}"]`);if(input)input.checked=true;}}}});
  document.querySelector(`[data-pair="${{i}}"][data-field="confidence"]`).value=row.confidence||'';
  document.querySelector(`[data-pair="${{i}}"][data-field="note"]`).value=row.note||'';
  if(row.overall_locked)lockOverall(i);
 }});
}});
</script></body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--harvey-root", type=Path, required=True)
    parser.add_argument("--ivo-root", type=Path, required=True)
    parser.add_argument("--human-panel", type=Path, default=Path("data/human-review-panel.json"))
    parser.add_argument("--eligibility", type=Path, default=Path("data/panel-eligibility.json"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="Use the first N tasks in the frozen panel order.")
    args = parser.parse_args()

    panel = json.loads(args.human_panel.read_text())
    eligibility = json.loads(args.eligibility.read_text())
    comparisons = [
        row
        for row in build_comparisons(args.harvey_root, args.ivo_root, panel, eligibility)
        if row["checkpoint"] == "step_70"
    ]
    if args.limit is not None:
        comparisons = comparisons[: args.limit]
    packet_id = "lab-rubric-externalities-" + hashlib.sha256(
        "|".join(row["comparison_id"] for row in comparisons).encode()
    ).hexdigest()[:12]
    lengths = [len(row["prompt"]) for row in comparisons]
    manifest = {
        "schema_version": 1,
        "packet_id": packet_id,
        "status": "BLINDED_REVIEW_PACKET",
        "comparison": "start_vs_step_70",
        "tasks": len(comparisons),
        "panel_study_id": panel.get("study_id"),
        "panel_status": panel.get("status"),
        "selection_rule": panel.get(
            "selection_rule",
            "Use the previously frozen human-panel order.",
        ),
        "packet_subset": (
            f"The first {args.limit} tasks from the frozen panel were included."
            if args.limit is not None
            else "Every task in the frozen panel was included."
        ),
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
