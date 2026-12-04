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
brings together 162 tasks from 40 contributors. [Harvey's Legal Agent
Benchmark](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark)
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
leave a job. Federal quality guidance identifies facts that commonly matter,
including who initiated the separation, why the claimant left, which
alternatives were available, and what efforts were made to preserve the
employment relationship. People who handle these claims will review the map,
and we will add the governing law for the selected state before constructing
the evaluation cases.

[`WORKFLOW_MAP.json`](WORKFLOW_MAP.json) records the current decisions, inputs,
outputs, failure modes, and supporting sources.

## How the study works

### 1. Map the work

Start with official process documents and quality standards. People who handle
these claims then review the map to confirm the important decisions, handoffs,
and ways the process can fail.

### 2. Build a broad evaluation

Create families of related matters rather than isolated questions. Each family
changes one legally important feature while holding the rest of the matter
fixed. Planned changes include a missing decisive fact, conflicting accounts,
an omitted legal source, and a different professional objective.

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

The current release defines the study and provides a first workflow map based
on public process and quality documents. Those documents do not provide the
final set of cases or the untouched evaluation set. No model ranking or result
from a smaller benchmark has been reported.

The next step is to select one state, review the workflow with people who
handle these claims, and construct the first families of related cases.

## Technical files

- [`PROTOCOL.json`](PROTOCOL.json): study rules, stages, outcomes, and the
  conditions for moving to each stage
- [`WORKFLOW_MAP.json`](WORKFLOW_MAP.json): first workflow map based on public
  process and quality documents
- [`workflow-map.schema.json`](workflow-map.schema.json): structure for process
  nodes and decisions
- [`matter-family.schema.json`](matter-family.schema.json): structure for
  related matters and controlled changes
- [`SOURCES.json`](SOURCES.json): research sources and their roles
- [`SOURCE_QUALIFICATION.json`](SOURCE_QUALIFICATION.json): source audits,
  permitted uses, and remaining requirements
- [`scripts/validate_protocol.py`](scripts/validate_protocol.py): design and
  source validation
- [`test_protocol.py`](test_protocol.py): integrity tests
- [`MANIFEST.sha256`](MANIFEST.sha256): file hashes used to verify the release

## Research basis

The protocol builds on official US Department of Labor process and quality
documents, RegLab's unemployment-insurance studies, legal workflow mapping,
comparative professional judgment, research on reliable evaluation, and methods
for reducing benchmark size. These sources inform the study design. The final
test determines whether the smaller benchmark actually works on new matters.
