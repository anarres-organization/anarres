# Does benchmark progress mean better legal work?

Legal AI systems are often compared through question accuracy or detailed
rubrics. These measurements can reveal important capabilities, but they do not
fully establish whether a lawyer would trust, revise, or use the resulting work.
This study asks when improvement on an explicit legal benchmark transfers to
better professional work on new matters.

## Current status

**Study design. No agent runs, lawyer judgments, or claim-bearing outcomes have
been collected.**

The committed protocol defines the intended claim, matter structure, review
sequence, protected evaluation boundary, and advancement gates. Candidate legal
sources and individual matters remain unqualified. No computation is authorized
by this record.

The source audit now distinguishes development resources from claim-bearing
evaluation matters. JudgmentBench is qualified for calibrating rubric and
lawyer-preference measurements. The five-task CoCoBench sample is qualified for
validating the document, rubric, and ideal-response interface. Both are public,
so neither can serve as the protected test of transfer to new professional
work.

RegLab's 250-question SPEC release provides a useful model for controlled
information sufficiency, but the repository has no explicit data license and
omits the agency adjudication guides used by the original study. We therefore
retain SPEC as a methodological reference and do not copy its questions into
this project. Exact revisions, artifact hashes, reuse findings, and permitted
development uses appear in
[`SOURCE_QUALIFICATION.json`](SOURCE_QUALIFICATION.json).

## Research question

> When a legal agent improves on a benchmark or explicit rubric, does its work
> also become more reliable and useful to lawyers?

The first study will address a bounded version of this question within selected
United States administrative-law workflows. It will not assign one score to
general legal ability.

## Why the study uses matter families

An isolated question can hide the behavior that legal work requires. A system
may need to identify a missing fact, retrieve an omitted authority, compare
plausible interpretations, adapt to the client's purpose, or withhold a
conclusion until the record is sufficient.

A **matter family** begins with one legal problem and contains controlled
versions that change one legally important feature. Planned changes include:

- complete facts and complete authority
- one decisive fact omitted
- one controlling authority omitted
- competing or unsettled authority introduced
- the same law and facts under a different professional objective
- irrelevant material added without changing the legal issue

Each change must be reviewed for legal realism before it can enter a development
or protected evaluation set.

## What agents may do

The proposed environment permits an agent to inspect the record, search supplied
documents, retrieve pinned legal sources, request missing information, compare
authorities, draft, validate, revise, qualify a conclusion, or escalate the
matter for review.

The study will not require one canonical action sequence. For every matter state,
legal reviewers will instead identify:

- information required before a reliable conclusion
- authority categories that must be considered
- a set of reasonable next actions
- actions that would be premature or unsafe
- conditions that justify qualification, deferral, or escalation

This structure allows different valid legal workflows while preserving direct
tests of whether the agent responds to the information available.

## Separate outcomes

The study keeps four forms of evidence separate.

### Direct checks

- factual accuracy against the record
- existence and validity of cited authority
- support between a source and the claim attached to it
- coverage of required jurisdictions or documents
- compliance with explicit procedural requirements

### Legal reasoning

- recognition of missing facts or law
- treatment of exceptions and conflicting authority
- quality of the arguments supporting plausible positions
- strength of the conclusion relative to the available evidence
- appropriateness of the next action

### Professional use

- blinded lawyer preference between work products
- whether either work product is suitable for use after review
- critical legal or factual omissions
- expected revision effort
- clarity, tone, concision, and suitability for the intended audience

### Process and cost

- sources and matter documents inspected
- clarification, retrieval, validation, and revision actions
- inference cost, latency, and failed attempts

No composite score is defined at this stage. The study will first test where
these measurements agree and where they support different conclusions.

## Review order

To limit anchoring on named criteria, a qualified reviewer will:

1. read the matter and intended use
2. compare blinded work products and record an overall preference
3. state whether either, both, or neither is professionally usable
4. estimate revision effort and identify any critical failure
5. provide a short explanation
6. complete named diagnostic questions

Reviewers will not see the system identity, benchmark score, training condition,
or any prediction about the matter.

## Study stages

### 1. Feasibility bank

Build six to eight public or collaboration-approved matter families. Legal
reviewers check source completeness, realism, and the acceptable action set.
Inexpensive agent runs may test the interface only after those checks pass.

### 2. Reliability pilot

Run several meaningfully different agent configurations and obtain overlapping
blinded lawyer comparisons. Measure how much results vary across matters, agent
runs, and reviewers. Use a generalizability analysis to attribute uncertainty to
each source and determine how many matters, runs, and reviewers are needed for
the intended comparison. The study will not choose a universal task count in
advance: adding matters cannot correct disagreement caused primarily by
reviewers, and adding reviewers cannot repair a narrow matter sample.

### 3. Development and protected sets

Construct a broader bank across several legal workflows. Complete matter
families, rather than neighboring items from the same family, enter the protected
set. Task rules, scoring code, model choices, and predictions are frozen before
protected professional outcomes are inspected.

### 4. Professional outcome test

Test whether benchmark scores, direct checks, and process measurements predict
lawyer preference, usability, and revision effort on protected matters. Report
ranking changes, disagreements, and unresolved comparisons.

### 5. Training-environment decision

Only after the evaluation is qualified, construct candidate training
environments around the observed failure modes. Compare them under the same
starting model, algorithm, and compute budget. Evaluate whether the selected
environment improves professional outcomes without weakening qualities omitted
from the training target.

## Initial scope

The preferred first setting is public administrative-law work, including
statutory research, evidence sufficiency, and adjudication support. This setting
contains missing facts, statutory dependencies, exceptions, institutional
duties, and decisions that may require investigation or deferral.

The exact workflow remains a design decision. Candidate sources must pass legal,
license, provenance, and task-construction review before any matter bank is
committed.

## Evidence boundary

This directory currently defines a research protocol. It does not contain:

- a qualified legal matter bank
- a protected evaluation set
- a system ranking
- lawyer preference outcomes
- evidence that one benchmark transfers to professional work
- evidence that one training environment is better

The existing [LAB rubric-externalities study](../rubric-externalities/README.md)
remains a separate test within one released continued-training trajectory. The
current project addresses a broader measurement question across controlled legal
matter families.

## Files

- [`PROTOCOL.json`](PROTOCOL.json): study stages, outcomes, protection rules, and
  advancement gates
- [`matter-family.schema.json`](matter-family.schema.json): experiment-local
  contract for base matters and controlled variants
- [`SOURCES.json`](SOURCES.json): public research sources that shape the protocol
- [`SOURCE_QUALIFICATION.json`](SOURCE_QUALIFICATION.json): pinned source audits,
  reuse findings, and unresolved qualification gates
- [`scripts/validate_protocol.py`](scripts/validate_protocol.py): protocol and
  source validation
- [`test_protocol.py`](test_protocol.py): integrity tests for the initial design
- [`MANIFEST.sha256`](MANIFEST.sha256): byte-exact hashes for the design record

## Related public research

The protocol builds on public RegLab work on legal benchmark design, statutory
research, abstention under insufficient evidence, and ongoing evaluation. It
also draws on legal comparative judgment, adaptive legal workflows, controlled
tests of missing information, and recent work on whether AI benchmarks measure
the concepts assigned to them. Exact source roles and versions appear in
[`SOURCES.json`](SOURCES.json).
