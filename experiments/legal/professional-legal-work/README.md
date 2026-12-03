# How small can a legal benchmark be without losing what matters?

Legal AI benchmarks often sample completed answers. Real legal work also
requires deciding what information is missing, which source controls, what to
do next, and when the record is not ready for a conclusion. A small custom
benchmark is useful only if it preserves those decisions and continues to
predict performance on new matters.

This project asks:

> What is the smallest benchmark that preserves the important decisions in a
> real legal workflow and predicts performance on untouched matters?

## Current status

**Source-grounded study design. No model evaluation, lawyer judgment, or
claim-bearing outcome has been collected.**

The first candidate workflow is unemployment-insurance nonmonetary fact
finding. It was selected because public federal documents define the workflow,
its quality checks, and the information required for common issue types.
RegLab's field study and SPEC benchmark also provide independent evidence that
this setting exposes consequential differences between plausible systems.
A 2023 Department of Labor claimant journey confirms the current importance of
fact finding, adjudication, and correcting incomplete or restrictive inquiries.

The map is a research draft. It must be checked by practitioners and completed
with the governing law for the chosen jurisdiction before it can generate
evaluation matters.

## First workflow

The initial map follows five stages documented by the US Department of Labor:

1. identify and assign the nonmonetary issue
2. gather relevant facts from the claimant, employer, and other sources
3. decide whether the record is sufficient or further inquiry is required
4. apply the governing law and policy
5. document the facts, reasoning, and determination

```mermaid
flowchart LR
    A[Identify and assign the issue] --> B[Gather relevant facts]
    B --> C{Is the record sufficient?}
    C -- No --> B
    C -- Yes --> D[Apply current law and policy]
    D --> E[Document the determination]
```

The first issue family is voluntary leaving. Federal quality guidance identifies
the facts that commonly matter, including who initiated the separation, why the
claimant left, what alternatives were available, and what efforts were made to
preserve the employment relationship. These are starting points for matter
construction, not a substitute for jurisdiction-specific law or legal review.

[`WORKFLOW_MAP.json`](WORKFLOW_MAP.json) records the current nodes, decisions,
inputs, outputs, failure modes, and source support.

## Study design

### 1. Map the work

Start with official process documents and quality standards. Practitioners then
check whether the map reflects how the work is actually performed. Every node
must identify its input, decision, output, and important failure modes.

### 2. Build a broad matter bank

Create related matter families rather than isolated questions. Each family
changes one legally important feature while holding the rest of the matter
fixed. Planned changes include a missing decisive fact, conflicting accounts,
an omitted authority, and a different professional objective.

Each matter can test five forms of evidence:

- whether the system reaches a supportable result
- whether it notices missing or conflicting information
- whether it uses the relevant law and record
- whether it chooses an appropriate next action
- whether a qualified reviewer would use the work after review

These outcomes remain separate. The study does not define one score for general
legal ability.

### 3. Reduce the benchmark

The broad bank is the reference evaluation. Candidate smaller panels must
preserve workflow decisions, rare but important failure modes, and pairwise
system conclusions on development matters. Statistical item-selection methods
are comparison baselines, not permission to remove a legally important branch.

The smallest benchmark is therefore the smallest panel that meets all frozen
coverage and predictive criteria. It is not simply the panel with the fewest
questions or the highest correlation on the development set.

### 4. Test on untouched matters

Complete matter families enter either development or protected evaluation,
never both. The workflow map, full bank, reduction rule, candidate panel, system
choices, and analysis code are frozen before protected outcomes are inspected.
The final test asks whether the smaller panel preserves conclusions from the
full evaluation on new matters.

### 5. Measure how much evidence is enough

Repeated model runs and overlapping blinded reviews separate variation due to
matters, systems, runs, and reviewers. The pilot then estimates how many of each
are needed for the intended decision. It does not assume that one task count is
adequate for every legal workflow.

## Evidence boundary

Public documents currently support the workflow map and development harness.
They do not yet provide a qualified matter bank or protected evaluation set.
The repository therefore contains no system ranking, professional-use claim, or
evidence that a reduced benchmark transfers to new matters.

RegLab SPEC remains a methodological reference because the released repository
does not state a data license and does not include the agency guidance used to
construct the benchmark. JudgmentBench and the CoCoBench sample are licensed
development resources, but their public tasks cannot serve as the protected
test. Exact revisions and reuse findings appear in
[`SOURCE_QUALIFICATION.json`](SOURCE_QUALIFICATION.json).

## Files

- [`PROTOCOL.json`](PROTOCOL.json): frozen design rules, stages, outcomes, and
  advancement gates
- [`WORKFLOW_MAP.json`](WORKFLOW_MAP.json): source-grounded draft of the first
  workflow
- [`workflow-map.schema.json`](workflow-map.schema.json): contract for process
  nodes and decisions
- [`matter-family.schema.json`](matter-family.schema.json): contract for related
  matters and controlled changes
- [`SOURCES.json`](SOURCES.json): research sources and their roles
- [`SOURCE_QUALIFICATION.json`](SOURCE_QUALIFICATION.json): source audits, reuse
  findings, and unresolved gates
- [`scripts/validate_protocol.py`](scripts/validate_protocol.py): design and
  source validation
- [`test_protocol.py`](test_protocol.py): integrity tests
- [`MANIFEST.sha256`](MANIFEST.sha256): byte-exact hashes for the public record

## Related work

The protocol builds on official US Department of Labor process and quality
documents, RegLab's unemployment-insurance studies, legal workflow mapping,
comparative professional judgment, validity-centered evaluation, and benchmark
reduction. Each source has a limited role. None establishes that the current
map is complete or that a reduced benchmark is valid before the protected test.
