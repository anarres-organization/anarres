# Workflow externalities in finance agents

Finance work can satisfy a visible task check while weakening a control that
makes the result usable. A workbook may contain the requested number and still
break when an input changes. A reconciliation may balance while omitting an
item, citing the wrong record, or bypassing approval. Environment selection
therefore needs to predict task utility and the risk of these failures
separately.

This study asks:

> Can starting-policy measurements identify finance environments that improve
> executable task completion at fixed cost while preserving control integrity
> and reviewable work?

The study follows the repository's
[protected-outcome standard](../../../docs/standards/protected-outcomes.md).

## What the source audit establishes

The audit identifies two executable lanes.

**Stateful controls.** Business Bench supplies generated accounting workflows,
executable acceptance checks, audit-log and state validation, and published
attempt provenance. FinBalance adds deterministic double-entry ledger replay,
expected journal entries and balance sheets, and 23 inconsistency labels. These
sources support protected outcomes for ledger integrity, authorization,
provenance, and unauthorized state changes.

**Spreadsheet quality.** MBABench 2.0 supplies 101 financial-modeling tasks,
golden workbooks, and a 12-category rubric across numerical accuracy, formula
structure, internal checks, auditability, and presentation. The paper and
website describe 129 criteria; the pinned repository rubric contains 132. The
numerical answer checks can serve as the nominal outcome while separately
frozen quality categories remain protected. The repository code is Apache-2.0,
while the dataset card reports a
nonstandard license; the release is qualified for local protocol design rather
than redistribution.

Finch and BlueFin broaden the design toward multi-file workflows and granular
professional spreadsheet quality. Finch reports human evaluation but does not
release its model outputs or human labels in the audited public dataset.
BlueFin's public subset is CC BY-NC 4.0. Both remain evaluation-design sources,
not interchangeable training data.

## Prospective environment decision

The stateful lane extends the four workflow generators already qualified by the
parent finance study. Candidate mixtures will vary reconciliation, exception
handling, formula lineage, evidence grounding, and approval behavior while
matching task count, tool permissions, and optimization budget. Measurements
under one starting policy will record nominal success, repeated-attempt
variation, control survival, state-transition validity, recovery, and cost.

Candidate identities, predictions, budgets, material guardrails, and evaluator
hashes must be frozen before training outcomes are opened. The primary utility
outcome remains executable task completion. Ledger ties, authorization,
provenance, and unauthorized state changes remain separate protected outcomes.
An aggregate gain cannot compensate for a material control failure.

The spreadsheet lane is a lower-cost evaluator qualification. It tests whether
pre-outcome workbook and policy measurements predict both numerical correctness
and the separately reported quality dimensions that make a model reviewable and
maintainable. It does not become a training claim until matched environment
interventions are run.

## Relationship to the released finance evidence

The finance program already predicts candidate ordering and regression risk
across public post-training studies. Those results concern transfer across
published interventions. This protocol tests whether an environment decision
also preserves properties that the nominal reward may omit. It follows the same
research sequence used in legal work: retain the original metric, add an
independent outcome, freeze predictions before that outcome is opened, and keep
the two trajectories separate.

## Reproduce the protocol checks

```bash
python -m unittest discover \
  -s experiments/finance/workflow-externalities \
  -p 'test_protocol.py'
```

The current release contains a source and protocol audit only. The matched
training panel has not been frozen or scored.
