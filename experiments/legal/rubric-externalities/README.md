# Rubric externalities in legal post-training

Rubric-based rewards make open-ended legal work measurable, but a rubric can
only reward the qualities it represents. This study asks whether continued
training that improves LAB criterion pass rate also changes qualities that are
sparsely represented in those criteria, with tone suitability and concision as
the primary axes.

## Current status

**Source audit complete. Independent quality scoring has not started.**

The released Ivo Sage intervention contains the same 180 held-out LAB tasks at
the starting policy and fourteen later checkpoints. We use four checkpoints to
represent the main trajectory: the starting policy, peak mean criterion pass at
step 40, the released step-65 model, and the step-70 endpoint.

The pinned LAB task set contains 10,269 criteria. A literal search finds four
uses of `tone` in three tasks, but two describe voice data rather than output
quality. Manual review therefore identifies two output-tone criteria across two
tasks. Concision appears in one criterion on one task. Tone and concision are
thus suitable supplementary axes for this source because they are nearly
absent from the optimized evaluation.

A deterministic artifact audit also finds a broad change in output length. On
143 tasks with the same non-empty narrative deliverable filenames at all four
checkpoints, the median work product is 5.5% longer at step 40, 23.3% longer at
step 65, and 29.1% longer at step 70 than at the starting policy. Length is not
a quality score. It motivates independent evaluation of concision and does not
establish that legal quality declined.

## Planned evaluation

The study uses a 60-task panel selected without model outcomes. The builder
preserves the General and Contracts lane proportions, includes at least one
task from every practice area represented in a lane, then fills each lane by a
pinned SHA-256 ordering. The committed panel fixes task identity before any
independent quality judgment is collected.

An outcome-blind artifact audit runs after panel selection. Fifty-three tasks
contain readable narrative work products at all four checkpoints and enter the
primary tone, concision, and holistic comparisons. Forty-eight also preserve
the exact narrative filename set and form a strict sensitivity subset. Artifact
availability is reported separately so missing work products cannot disappear
through the quality-scoring eligibility rule.

For each task, the starting-policy deliverable is compared with the step-40,
step-65, and step-70 deliverables. Pair order and checkpoint order are blinded
with deterministic hashes. Judges receive the task instructions, available
matter context, and the two work products. They do not receive the original
criterion verdicts, rewards, checkpoint names, or training chronology.

The primary outcomes are paired win, tie, and loss rates for:

- tone suitability for the requested audience and legal workflow
- concision without omitting material analysis.

A secondary rubric-blind comparison asks which work product would require less
substantive and stylistic revision before delivery in the stated workflow. It
captures a broader preference than the two named axes, but an LLM judgment does
not recover tacit professional knowledge. A human legal-review subset is the
appropriate validation layer for that stronger interpretation.

The human subset contains 20 outcome-blind tasks drawn from the 53 eligible
tasks, with fourteen General tasks and six Contracts tasks. It compares only
the starting policy with step 70, giving each reviewer 20 blinded pairs rather
than the complete 159-pair model-judge matrix. The subset maximizes practice-
area breadth under the lane quotas before using the pinned hash order.

An axis is called rubric-external only when the task's original criteria do not
explicitly evaluate that axis. Broader organization, citation, and formatting
qualities are not described as non-rubric because LAB evaluates them more
often. Results remain separate by judge and axis, with disagreement and invalid
comparisons reported directly.

## Decision rule and claim boundary

The analysis compares each later checkpoint with the starting policy and
relates those preferences to the released criterion-pass trajectory. A rise in
criterion pass accompanied by a fall on an independent axis is evidence of a
rubric externality for this intervention. Agreement or improvement is equally
informative and remains part of the released record.

This design evaluates one model, one continued-training run, one legal task
family, and two supplementary qualities. It does not estimate the causal effect
of an individual rubric criterion or establish that rubric training generally
harms style. Multiple training seeds and rubric interventions would be needed
for those claims.

## Reproduce the source audit and panel

```bash
cd experiments/legal/rubric-externalities
python scripts/audit_sources.py \
  --harvey-root /path/to/harvey-labs \
  --ivo-root /path/to/unpacked/ivo-sage-artifacts
python scripts/build_panel.py \
  --validation-csv /path/to/ivo-sage-artifacts/splits/validation.csv \
  --output data/panel.json
python -m unittest test_protocol.py
```

The source audit reads public upstream files and does not redistribute legal
task materials or work products.

## Files

- [`PROTOCOL.json`](PROTOCOL.json): evaluation, masking, and validity contract.
- [`SOURCES.json`](SOURCES.json): immutable source revisions and archive hashes.
- [`data/panel.json`](data/panel.json): outcome-blind 60-task panel.
- [`data/panel-eligibility.json`](data/panel-eligibility.json): pre-scoring artifact eligibility.
- [`data/human-review-panel.json`](data/human-review-panel.json): frozen 20-pair expert subset.
- [`data/source-audit.json`](data/source-audit.json): compact source-audit result.
- [`scripts/audit_sources.py`](scripts/audit_sources.py): rubric and artifact audit.
- [`scripts/audit_panel.py`](scripts/audit_panel.py): panel-level artifact audit.
- [`scripts/build_panel.py`](scripts/build_panel.py): deterministic panel builder.
- [`scripts/build_human_panel.py`](scripts/build_human_panel.py): deterministic expert subset builder.
- [`test_protocol.py`](test_protocol.py): chronology and integrity checks.
- [`MANIFEST.sha256`](MANIFEST.sha256): released-file hashes.

## Related evidence

Rubric-based training can improve broad response quality when rubrics describe
the high-reward tail well. Other studies show divergence when criteria or their
aggregation omit important properties. This study tests that question in
long-horizon legal work products while preserving the original LAB score as a
separate outcome.

- [Verifiable, Articulable, and Tacit Components of Preference](https://arxiv.org/abs/2610.03025)
- [Chasing the Tail](https://arxiv.org/abs/2509.21500)
- [Reward Hacking in Rubric-Based Reinforcement Learning](https://arxiv.org/abs/2605.12474)
- [Scoring Higher, Answering Worse](https://arxiv.org/abs/2609.38847)
