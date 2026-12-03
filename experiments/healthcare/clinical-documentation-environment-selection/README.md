# Clinical-documentation environment selection

**Status:** source qualification and prospective protocol implemented. No
candidate training outcomes have been opened.

This study asks whether starting-model measurements can select a
clinical-documentation training environment before matched post-training. It
also asks whether those measurements identify encounter groups or fact types
that will regress after training.

The first panel combines two complementary public sources. MTS-Dialog provides
section-level dialogue-to-note examples. ACI-Bench provides complete synthetic
encounters and visit notes. PriMock57 is reserved as an external mock-primary-
care target once its local checkout and audio or transcript contract are
qualified. Source records remain outside this repository.

## Outcomes

The study reports four outcome families:

1. **Benchmark performance:** source-native automatic metrics on held-out
   MTS-Dialog and ACI-Bench tasks. Metrics remain separate by source and are
   not collapsed into one cross-source benchmark score.
2. **Overall note quality:** blinded holistic review and an all-pass rate that
   requires factual support, completeness, clinical correctness, and usable
   structure.
3. **Correction burden:** edits needed to reach the reference or an acceptable
   reviewed note. Edit distance is a proxy unless review time is measured.
4. **Regressions:** candidate-minus-starting-model changes by source, note
   section, encounter length, transcript condition, and clinically important
   fact type.

No aggregate score can erase a critical-fact regression. Medication, dose,
allergy, diagnosis, and plan failures remain visible even when average quality
improves.

## Study chronology

1. Audit source revisions, licenses, split counts, and cross-split overlap.
2. Freeze the starting model, prompt, tokenizer, evaluator identities, and
   fixed training-token budget.
3. Run repeated starting-model measurements on candidate and development
   examples.
4. Construct the candidate panel without reading candidate-model outcomes.
5. Fit prediction and abstention rules on development interventions only.
6. Freeze aggregate utility and regression predictions for the prospective
   candidates.
7. Train every candidate with the same optimizer, token budget, and seeds.
8. Open outcomes only after the complete run matrix and artifact identities
   pass the release gate.
9. Report ordering, allocation regret, calibration, subgroup regressions, and
   measurement cost.

[`PROTOCOL.json`](PROTOCOL.json) fixes the scientific question and boundaries.
[`SCORING_CONTRACT.json`](SCORING_CONTRACT.json) defines the required outcome
record. [`CANDIDATE_RULES.json`](CANDIDATE_RULES.json) defines the initial
candidate-construction rules. These records remain draft inputs until the
starting model, tokenizer, evaluator calibration, budget, and seeds are fixed.

## Source audit

Clone each source at the revision recorded in [`SOURCES.json`](SOURCES.json),
then run:

```bash
python scripts/audit_sources.py \
  --mts-dialog /path/to/MTS-Dialog \
  --aci-bench /path/to/aci-bench \
  --output /tmp/clinical-documentation-source-audit.json
```

The audit records identities, counts, required columns, licenses, within-split
duplicates, and exact dialogue-note overlap across splits. Candidate
construction keeps one representative of each exact training duplicate and
removes the two declared MTS-Dialog training records that duplicate held-out
content. Any undeclared overlap blocks qualification. The audit does not copy
source text into Anarres.

## Candidate construction

After starting-model measurements exist, create a draft membership plan:

```bash
python scripts/build_candidate_panel.py \
  --mts-dialog /path/to/MTS-Dialog \
  --aci-bench /path/to/aci-bench \
  --measurements /path/to/starting-measurements.jsonl \
  --target-approx-tokens 200000 \
  --output /tmp/clinical-documentation-candidates.json
```

The output contains task identities and repetitions, not clinical text. The
approximate token budget is only a design check. A prospective freeze requires
exact counts from the frozen tokenizer and training renderer.

After every frozen candidate and seed passes the completeness gate, score the
result matrix with:

```bash
python scripts/score_candidate_results.py \
  --freeze /path/to/EXPERIMENT_FREEZE.json \
  --starting-results /path/to/starting-results.jsonl \
  --candidate-results /path/to/candidate-results.jsonl \
  --output /tmp/clinical-documentation-results.json
```

The scorer refuses incomplete matrices and infrastructure-invalid executions.
It reports all-pass allocation regret, benchmark and holistic quality, edit
burden, task regressions, critical-fact regressions, and cohort changes.

## Evidence boundary

The public datasets make this experiment reproducible, but they are synthetic
or mock encounters and do not establish clinical effectiveness. Automatic
metrics do not replace clinician review. The starting-model measurements are
predictors, not post-training outcomes. Results from development interventions
must not be relabeled as prospective evidence.
