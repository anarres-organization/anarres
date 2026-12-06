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

Here, a trace prefix contains the events observed through a fixed execution
step. The eligible population at each landmark contains attempts still running
at that step. Leakage means that a predictor uses information that would not be
available then, such as the final reward, final trajectory length, grader
verdict, later events, or an identity that acts as a shortcut to the outcome. A
scaffold is the software harness that connects the model to tools and the
environment.

## First development baseline

The first source is the released corpus from *Failure as a Process*. The
upstream audit accounts for 1,869 intended task-scaffold-model combinations: 9
have no released trajectory, 66 have no usable outcome, and 1,794 enter the
published analysis. The released summaries do not contain a uniform field that
distinguishes infrastructure failures among the 66 excluded runs, so this study
does not turn them into model failures.

The [source qualification](SOURCE_QUALIFICATION.json) reproduces the 1,794
analyzed trajectories, 89 tasks, three scaffolds, seven models, and 63,276
steps. At the eight-step landmark, 1,569 attempts are still active and 225 have
already ended. The predictor sees exactly the first eight observed steps of
each active attempt. Outcome, final trajectory length, and later events are not
predictor features.

The exploratory comparison uses complete-task, complete-scaffold, and
complete-model holdouts. The surface condition includes text and output volume,
error rate, and the frequency of outcome-related words. The
second condition adds predefined structural behavior features for repetition,
short cycles, action diversity, inspection, editing, verification, and response
to errors.

| Holdout | Surface log loss | Surface + structural log loss | Reduction | Task-bootstrap 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Task | 0.637 | 0.654 | -0.017 | [-0.039, 0.001] |
| Scaffold | 0.759 | 0.781 | -0.021 | [-0.039, -0.004] |
| Model | 0.625 | 0.624 | 0.002 | [-0.012, 0.016] |

The structural features do not pass the advancement gate. They produce a small
and uncertain improvement under complete-model holdout, while task and scaffold
log loss become worse. AUROC increases slightly in all three comparisons, which
is not enough when the intended use requires calibrated probabilities.

The [landmark sweep](DEVELOPMENT_LANDMARK_SWEEP.json) repeats the task-held-out
comparison after 1, 2, 4, 8, and 16 observed steps. Structural features worsen
task-held-out log loss at every landmark. The 16-step interval excludes zero in
the harmful direction. Generic counts of loops, edits, and checks are therefore
not yet an adequate transferable representation for this source.

A stronger paper-based reimplementation maps commands to eight semantic
activities and measures state visits, transitions, self-loops, entropy, errors,
and output volume. At step eight, its sparse predictor improves log loss by
0.004 under complete-model holdout and 0.016 under complete-scaffold holdout.
It worsens complete-task holdout by 0.018, with a task-clustered 95% interval of
[-0.033, -0.004]. At step 16, the scaffold improvement is larger, but the task
effect remains uncertain. The representation therefore captures some model-
and harness-specific structure without establishing transfer to unseen tasks.
It also does not pass the advancement gate.

The classifier specification from *Automata from Agent Traces* uses class
weighting for ranking. It raises AUROC slightly on model and scaffold holdouts
here but worsens probability loss and calibration. The claim-bearing condition
uses an unweighted sparse classifier because Anarres needs both probability
forecasts and rankings. This is a paper-based reimplementation; the source audit
found no executable upstream implementation.

An earlier development pass sampled a fixed fraction of each completed
trajectory. That rule used final trajectory length and is invalid for a live
prediction. [`DEVELOPMENT_PREFIX_SWEEP.json`](DEVELOPMENT_PREFIX_SWEEP.json) is
retained only as a post-hoc sensitivity analysis; it is not claim-bearing.

These numbers are development evidence. The source, prefix, and feature set
were selected after the outcomes were public. See
[`DEVELOPMENT_BASELINE.json`](DEVELOPMENT_BASELINE.json) for the complete
scores and evidence boundary.

## Next comparisons

The next two comparisons test the pipeline before introducing a learned
behavior scorer:

1. complete the released descriptive `t_commit` reproduction from *Failure as
   a Process* without treating it as a causal point of no return; the sample and
   request construction reproduce, while the raw model responses needed to
   rerun the scorer are absent from the release
2. qualify a second trace source with native outcomes and execution metadata,
   then test the frozen surface and state-transition representations across
   sources.

Only after those checks will the study induce human-readable behavior
candidates on development sources and test them on untouched task, model,
scaffold, and source groups. The primary metric remains held-out log-loss
reduction over the surface condition. Brier score, AUROC, calibration, and
abstention are secondary. A behavior advances only if it transfers across
complete task families and at least one of model or scaffold. Source identity
prediction is a leakage audit, not evidence of useful behavior.

The exact partial-reproduction boundary is recorded in
[`UPSTREAM_T_COMMIT_AUDIT.json`](UPSTREAM_T_COMMIT_AUDIT.json).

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
  --source-accounting /path/to/validation/corpus_filtering/filtering_audit.json \
  --source-revision d80f527918762bdb2dc0c6746964d908198ee10b \
  --landmark-step 8 \
  --output SOURCE_QUALIFICATION.json

python scripts/trace_study.py export \
  --source-root /path/to/merged_trajectories \
  --annotations /path/to/data/traj_data_v2_all89tasks.json \
  --landmark-step 8 \
  --output /tmp/anarres-trace-prefixes.jsonl

uv run --group surrogate-test python scripts/trace_study.py score \
  --input /tmp/anarres-trace-prefixes.jsonl \
  --output DEVELOPMENT_BASELINE.json

uv run --group surrogate-test python scripts/trace_study.py landmark-sweep \
  --source-root /path/to/merged_trajectories \
  --annotations /path/to/data/traj_data_v2_all89tasks.json \
  --source-revision d80f527918762bdb2dc0c6746964d908198ee10b \
  --output DEVELOPMENT_LANDMARK_SWEEP.json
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
