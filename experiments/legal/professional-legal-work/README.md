# How small can a legal benchmark be without losing what matters?

Legal AI benchmarks often score completed answers. Real legal work also
requires deciding which facts are missing, which legal sources govern, what to
do next, and whether the available information supports a conclusion. A useful
custom benchmark must preserve those decisions and continue to predict
performance on new matters.

This project asks:

> What is the smallest benchmark that preserves the important decisions in a
> real legal workflow and predicts performance on untouched matters?

## Why this matters

Legal benchmarks become expensive quickly. [LegalBench](https://hazyresearch.stanford.edu/legalbench/)
brings together 162 tasks from 40 contributors. The [Legal Agent
Benchmark](https://www.vals.ai/benchmarks/hlab)
contains more than 1,200 agent tasks and 75,000 expert-written criteria.
Extending that level of coverage to each new workflow requires realistic cases,
detailed scoring criteria, repeated model runs, and qualified review.

The eventual goal is a repeatable method for building custom, holistic
benchmarks across legal workflows. Each benchmark would cover the decisions,
actions, and failure modes that matter while using the fewest cases and expert
reviews needed to support a trustworthy conclusion. This first study tests that
method in one workflow before extending it further.

## First workflow

We begin with unemployment-insurance fact finding, the process used to gather
facts and resolve eligibility questions that are not about benefit amount.
Public US Department of Labor documents describe the workflow, its quality
checks, and the information needed for common issues. RegLab's field study and
SPEC benchmark independently show why this setting matters: plausible AI
systems can miss necessary follow-up questions or reach a conclusion before
enough information is available.

The initial workflow has five stages:

1. identify the issue that needs to be resolved
2. gather relevant facts from the claimant, employer, and other sources
3. decide whether enough information is available or further inquiry is needed
4. apply the governing law and policy
5. document the facts, reasoning, and determination

```mermaid
flowchart LR
    A[Identify the issue] --> B[Gather relevant facts]
    B --> C{Is there enough information?}
    C -- No --> B
    C -- Yes --> D[Apply current law and policy]
    D --> E[Document the determination]
```

The first set of cases concerns voluntary leaving, where a claimant chose to
leave a job. We selected California for the first source-development pass.
California publishes the guide used by department personnel, issue-specific
fact-finding questions, determination language, and binding appeal precedent.
Together with federal quality guidance, these sources identify facts that
commonly matter: who initiated the separation, why the claimant left, which
alternatives were available, and what efforts were made to preserve the
employment relationship. People who handle these claims will review the map
before the first evaluation cases are finalized.

Within voluntary leaving, the first narrow branch is leaving one job for
another. It provides a controlled starting point because the public guide names
four distinct questions: whether the new job was definite, substantially
better, at least as permanent, and reasonable to accept under the
circumstances. A related case can change one of those features while preserving
the rest. The branch also tests whether a system asks for a missing start date
or job term instead of reaching a premature result.

The first case families are grounded in six published California precedent
decisions. Together, they distinguish a firm offer from a possibility, show how
the analysis changes when an offer is withdrawn, and compare pay, location,
hours, permanence, and temporary work. We use these decisions to identify the
legal boundaries that cases must cover. The protected evaluation will use new
fact patterns rather than copies of the published decisions.

[`WORKFLOW_MAP.json`](study/WORKFLOW_MAP.json) records the current decisions,
inputs, outputs, failure modes, and supporting sources.
[`JURISDICTION_SELECTION.json`](study/JURISDICTION_SELECTION.json) records why
California was selected over the other public candidates we reviewed.
[`CASE_FAMILY_PLAN.json`](study/CASE_FAMILY_PLAN.json) defines the coverage and
controlled changes required before case writing begins.
[`DECISION_SOURCE_MAP.json`](study/DECISION_SOURCE_MAP.json) records the
published decisions behind those changes and the limited role of public
decision collections from other states.
[`REVIEW_GUIDE.md`](study/REVIEW_GUIDE.md) provides the questions used to check
the workflow and first case families with people who handle these claims. It
also gives a decision-boundary checklist for reviewing the evidence and
expected process in each planned family.

## Pilot scope and data

The public guidance and six California precedents define the workflow and legal
boundaries. They are not the evaluation cases. The benchmark will use original,
reviewed case families grounded in those sources.

The first construction target is eight development families, with two families
for each of the four legal questions above. Every family contains a complete
case and four controlled versions: a missing decisive fact, conflicting party
accounts, one legally important change, and an irrelevant-detail control. This
produces 40 development matters. At least four additional families, or 20
matters, will be kept for the final test and enlarged if the development pilot
shows that more evidence is needed. These values scope the first pilot; they do
not assume that this amount of evidence is sufficient.

The pilot will compare two model families under two fixed conditions: direct
response and a structured, authority-aware workflow. Three initial runs per
system and development matter produce 480 outputs for measuring variation.
Direct checks cover facts, authority, information sufficiency, next actions,
and whether a determination is supportable. Blinded reviewers separately
assess professional usefulness and revision effort. Complete case families are
assigned to development or final evaluation before any model is run, so
related versions cannot leak across the split.

[`PILOT_SCOPE.md`](study/PILOT_SCOPE.md) states the proposed joint pilot in
plain language. [`DATA_PLAN.json`](study/DATA_PLAN.json) records each data
layer, the initial construction targets, the review design, and everything that
must be frozen before the final test.

The study can begin with public sources while preserving a stronger path for
authorized historical records. [`PUBLIC_DATA_PATH.md`](study/PUBLIC_DATA_PATH.md)
states what official public decisions can and cannot establish.
[`HISTORICAL_CASE_DATA_REQUIREMENTS.md`](study/HISTORICAL_CASE_DATA_REQUIREMENTS.md)
defines the minimum fields and safeguards needed before historical records can
support the final test. Restricted records never enter this repository.

## How the study works

### 1. Map the work

Start with official process documents and quality standards. People who handle
these claims then review the map to confirm the important decisions, handoffs,
and ways the process can fail.

### 2. Build a broad evaluation

Create families of related matters rather than isolated questions. Each family
changes one legally important feature while holding the rest of the matter
fixed. Each family contains a complete record, a missing decisive fact,
conflicting accounts, one legally important change, and an irrelevant-detail
control.

The evaluation keeps five questions separate:

- Does the system reach a result supported by the available facts and law?
- Does it notice missing or conflicting information?
- Does it use the relevant facts and legal sources?
- Does it choose an appropriate next action?
- Would a qualified reviewer use the work after review?

The study does not collapse these outcomes into one score for general legal
ability.

### 3. Find the smallest sufficient benchmark

The broad evaluation serves as the reference. We then test smaller panels to
find the smallest one that preserves the important workflow decisions, rare
but consequential failures, and conclusions about the systems being compared.

Statistical selection methods provide useful baselines. They cannot remove a
task solely because it is rare or weakly correlated when that task covers an
important decision or failure mode.

### 4. Test it on new matters

Entire groups of related cases are assigned either to development or to the
final test. The workflow map, broad evaluation, reduction rule, smaller panel,
systems, and analysis are fixed before final results are inspected. We then
test whether the smaller benchmark reaches the same conclusion as the broad
evaluation on new matters.

### 5. Determine how much testing and expert review is enough

Repeated model runs and overlapping blinded reviews show how much results vary
across matters, systems, runs, and reviewers. The pilot uses that variation to
estimate the fewest matters, runs, and expert reviews needed for the intended
comparison without weakening the conclusion.

## Current status

We have completed the initial study design, mapped the first workflow, selected
California for the first source-development pass, and selected leaving for
other work as the first narrow branch. Six published California precedents now
anchor the first case-family plan. Official decision collections from five
other states provide an independent check on recurring case structures. The
pilot also separates work that can proceed from public sources from the
stronger test enabled by authorized, deidentified historical records. The next
step is to review the workflow and case-family outlines with people who handle
these claims before drafting the original cases.

## Technical files

- [`PROTOCOL.json`](study/PROTOCOL.json): study rules, stages, outcomes, and the
  conditions for moving to each stage
- [`PILOT_SCOPE.md`](study/PILOT_SCOPE.md): concrete first pilot and division
  of work
- [`DATA_PLAN.json`](study/DATA_PLAN.json): source, case, model, review, and
  protected-test data
- [`PUBLIC_DATA_PATH.md`](study/PUBLIC_DATA_PATH.md): public-source route and
  its limits
- [`HISTORICAL_CASE_DATA_REQUIREMENTS.md`](study/HISTORICAL_CASE_DATA_REQUIREMENTS.md):
  minimum requirements for an authorized historical-record test
- [`WORKFLOW_MAP.json`](study/WORKFLOW_MAP.json): first workflow map based on
  public process and quality documents
- [`study/`](study): sources, schemas, validation code, tests, and release hashes

## Research basis

The protocol builds on official US Department of Labor process and quality
documents, RegLab's unemployment-insurance studies, legal workflow mapping,
comparative professional judgment, research on reliable evaluation, and methods
for reducing benchmark size. These sources inform the study design. The final
test determines whether the smaller benchmark actually works on new matters.
