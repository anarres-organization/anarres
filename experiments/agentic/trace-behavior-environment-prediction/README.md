# Agent-trace behavior and environment prediction

**Status:** public source qualified; first development baseline released. No
prospective trace or environment-selection claim has been established.

This study asks whether behaviors visible in a starting policy's execution
traces help predict two outcomes:

1. whether an individual attempt will succeed
2. how training on the candidate environment will change held-out performance.

The second question is the Anarres contribution. A trace can predict its own
outcome without telling us whether the environment supplies useful training
experience. This study therefore treats attempt-level prediction as a
qualification step for an environment-level forecast, not as the final result.

## Why traces may help

Aggregate reward hides how an agent interacted with an environment. Two
candidate environments can have the same starting-policy pass rate while
eliciting different patterns of exploration, repetition, recovery,
verification, and tool use. Those differences may identify experience that is
learnable, redundant, brittle, or likely to produce a regression.

The program tests that hypothesis without assuming that a plausible behavior
description is useful. Each representation must improve a held-out prediction
after ordinary prefix statistics and possible outcome shortcuts are included.

## Study structure

```text
native trace
    -> outcome-blind prefix
    -> common event representation
    -> surface and leakage features
    -> structural or discovered behavior scores
    -> held-out attempt forecast
    -> candidate-environment aggregates
    -> held-out post-training forecast
    -> select or abstain
```

The common representation preserves source identity for auditing but excludes
source, model, scaffold, and outcome identity from predictor features. Native
traces remain the evidence of record. The representation is a study-local view,
not a replacement for ATIF or another source format.

Here, a trace prefix is the earliest declared fraction of one attempt. Leakage
means that a predictor uses information that would not be available at that
point, such as the final reward, grader verdict, later events, or an identity
that acts as a shortcut to the outcome. A scaffold is the software harness that
connects the model to tools and the environment.

## First development baseline

The first source is the released corpus from *Failure as a Process*. The
[source qualification](SOURCE_QUALIFICATION.json) covers 1,794 trajectories,
89 tasks, three scaffolds, seven models, and 63,276 steps. The predictor sees
only the first 10% of each trajectory. Outcome and post-prefix events are not
predictor features.

The exploratory comparison uses complete-task, complete-scaffold, and
complete-model holdouts. The surface condition includes prefix length, text and
output volume, error rate, and the frequency of outcome-related words. The
second condition adds predefined structural behavior features for repetition,
short cycles, action diversity, inspection, editing, verification, and response
to errors.

| Holdout | Surface AUROC | Surface + structural behavior AUROC | AUROC change |
| --- | ---: | ---: | ---: |
| Task | 0.629 | 0.620 | -0.009 |
| Scaffold | 0.580 | 0.574 | -0.006 |
| Model | 0.655 | 0.651 | -0.004 |

The structural features do not add predictive value at the 10% prefix. Log
loss and Brier score also become worse in every holdout. This negative result
rules out a convenient shortcut: generic counts of loops, edits, and checks are
not yet an adequate trace representation for this source.

The [prefix sweep](DEVELOPMENT_PREFIX_SWEEP.json) repeats the comparison at 2%,
5%, 10%, and 25%. Structural features never improve task-held-out log loss. At
2%, they reduce model-held-out log loss by 0.0085 and scaffold-held-out log loss
by 0.0080, but task-held-out log loss becomes 0.0011 worse. The small early
gains therefore appear tied to model or scaffold behavior rather than transfer
to unseen tasks.

These numbers are development evidence. The source, prefix, and feature set
were selected after the outcomes were public. See
[`DEVELOPMENT_BASELINE.json`](DEVELOPMENT_BASELINE.json) for the complete
scores and evidence boundary.

## Next comparison

The next comparison will induce human-readable behavior candidates on a
development partition, score those behaviors on outcome-blind prefixes, and
test their incremental value on untouched groups. It will compare:

1. prevalence only
2. surface and possible leakage features
3. predefined structural behavior features
4. discovered behavior features
5. surface plus structural and discovered behavior features.

The primary metric is held-out log-loss reduction over the surface condition.
Brier score, AUROC, calibration, and abstention are secondary. A behavior
advances only if it transfers across complete task families and at least one of
model or scaffold. Source identity prediction is reported as a leakage audit,
not as evidence of useful behavior.

## Environment-level test

Attempt-level behavior scores will be aggregated only after the trace benchmark
passes its transfer gate. For each candidate environment, repeated
starting-policy attempts produce behavior prevalence, variation, recovery, and
coverage measurements. An environment predictor then compares existing Anarres
measurements with and without the trace measurements under complete-intervention
holdouts.

The endpoints are candidate ordering, allocation regret, regression-event
calibration, uncertainty coverage, measurement cost, and the option not to
train. A trace representation is useful to Anarres only if it improves one of
these decisions on an unseen training intervention.

## Role in bounded improvement loops

If the environment-level test succeeds, trace measurements can close a bounded
loop: measure a starting policy, identify productive and harmful behavior,
design a candidate environment, forecast its effects, select or abstain, run the
intervention, and add the verified outcome to the surrogate archive. This is a
testable route toward automated environment design. It does not establish that
an open-ended self-improvement loop is safe or effective.

Full-trace reward inference for non-verifiable tasks is a later experiment.
Inverse reinforcement learning is not identifiable from demonstrations without
additional assumptions, so inferred objectives must remain separate from
observed outcomes and receive their own intervention test.

## Reproduce the baseline

Clone the pinned source in [`SOURCES.json`](SOURCES.json), verify the three raw
archive hashes, and extract them so that `merged_trajectories/` contains the
task, scaffold, and model directories. Then run:

```bash
python scripts/trace_study.py qualify \
  --source-root /path/to/merged_trajectories \
  --annotations /path/to/data/traj_data_v2_all89tasks.json \
  --source-revision d80f527918762bdb2dc0c6746964d908198ee10b \
  --output SOURCE_QUALIFICATION.json

python scripts/trace_study.py export \
  --source-root /path/to/merged_trajectories \
  --annotations /path/to/data/traj_data_v2_all89tasks.json \
  --output /tmp/anarres-trace-prefixes.jsonl

uv run --group surrogate-test python scripts/trace_study.py score \
  --input /tmp/anarres-trace-prefixes.jsonl \
  --output DEVELOPMENT_BASELINE.json

uv run --group surrogate-test python scripts/trace_study.py sweep \
  --source-root /path/to/merged_trajectories \
  --annotations /path/to/data/traj_data_v2_all89tasks.json \
  --source-revision d80f527918762bdb2dc0c6746964d908198ee10b \
  --output DEVELOPMENT_PREFIX_SWEEP.json
```

Generated prefix rows remain outside Git because they contain outcome-bearing
development records. Only the content-addressed aggregate result is released.

## Evidence boundary

- This release does not show that discovered behaviors predict outcomes.
- It does not show transfer across trace sources or task domains.
- It does not show that trace measurements predict post-training utility.
- It does not justify early stopping, reward shaping, data filtering, or
  environment selection.
- Infrastructure-invalid attempts must remain separate from scientific failure
  in every later source.

The governing design is in [`PROTOCOL.json`](PROTOCOL.json). The literature and
design decisions are summarized in [`LITERATURE.md`](LITERATURE.md).
