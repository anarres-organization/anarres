# Agent-trace behavior and environment prediction

**Status:** two public trace datasets qualified; within-source and cross-source
development baselines released; existing environment panels audited. No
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

The second source is the pinned Wild-Trajectory release. Its qualifier admits
8,575 full-fidelity ATIF trajectories across 12 sources, 73 models, 27
harnesses, and 11 task types. The admitted panel contains 7,538 binary outcomes
and 1,037 partial-credit outcomes. It excludes 19,228 rows with lossy traces,
unadmitted license labels, or missing outcomes. The exclusions are recorded in
[`WILD_TRAJECTORY_QUALIFICATION.json`](WILD_TRAJECTORY_QUALIFICATION.json).

The cross-source comparison uses the same fixed observed-step landmarks for
every trace. Binary outcomes will be evaluated with probability metrics.
Partial-credit outcomes will retain their native values and be evaluated
separately rather than converted into pass/fail labels. The conditions are:

1. surface prefix features
2. the current state-transition representation
3. the released A-B-D functional behavior annotations, truncated at the same
   landmark.

The evaluation holds out complete sources, task types, models, and harnesses.
It tests whether a representation transfers, not whether it can identify the
source that produced the trace.

## Cross-source development baseline

At the eight-step landmark, 7,534 admitted trajectories remain active. The
binary analysis contains 6,584 trajectories. Adding the generic structural
features to the surface condition reduces held-out-source log loss by 0.002,
with a source-bootstrap 95% interval of [-0.009, 0.020]. Both learned
conditions are worse than the training-fold prevalence forecast. The features
therefore do not improve calibrated binary prediction across sources.

The partial-credit analysis contains 950 trajectories from four sources.
Adding the structural features reduces held-out-source mean squared error by
0.0276 relative to surface features, with a source-bootstrap interval of
[0.0057, 0.0435]. Its mean squared error is 0.1019, compared with 0.1088 for
the training-fold mean. The same representation worsens held-out-task-type
error by 0.0119. This is evidence of source-level partial-credit signal, not a
general behavior representation.

The released A-B-D annotations join exactly to all 60,272 prefix steps in the
panel. The prefix-safe functional condition uses behavior frequencies and
transitions from those annotations. It improves binary held-out-model log loss
by 0.003 relative to surface features, or 0.008 when combined with the generic
structural features. The latter interval is [0.0016, 0.0161]. It worsens the
held-out-source, held-out-task-type, and held-out-harness comparisons. It also
does not improve the partial-credit comparisons.

The result is consistent with the source paper's purpose: the annotations carry
model-attributable behavior, but they do not form a general outcome
representation. Neither cross-source condition passes the trace advancement
gate. The next Anarres test is environment-level: aggregate the frozen trace
measurements for candidate environments and test whether they improve ordering,
regression, regret, or abstention on an independently trained intervention.

The generic aggregate result is in
[`CROSS_SOURCE_DEVELOPMENT_BASELINE.json`](CROSS_SOURCE_DEVELOPMENT_BASELINE.json),
and the behavior result is in
[`CROSS_SOURCE_BEHAVIOR_BASELINE.json`](CROSS_SOURCE_BEHAVIOR_BASELINE.json).
The deterministic export and annotation receipts are
[`WILD_PREFIX_EXPORT.json`](WILD_PREFIX_EXPORT.json) and
[`WILD_BEHAVIOR_ANNOTATION_QUALIFICATION.json`](WILD_BEHAVIOR_ANNOTATION_QUALIFICATION.json).

Open-ended behavior discovery remains deferred. The current baselines do not
justify adding another learned scorer before the environment-level comparison.
For any later trace-level result, the primary metric remains held-out log-loss
reduction over the surface condition. Brier score, AUROC, calibration, and
abstention are secondary. A behavior advances only if it transfers across
complete task families and at least one of model or harness. Source identity
prediction is a leakage audit, not evidence of useful behavior.

The exact partial-reproduction boundary is recorded in
[`UPSTREAM_T_COMMIT_AUDIT.json`](UPSTREAM_T_COMMIT_AUDIT.json).

## Environment-level test

Qualified trace features may enter an exploratory environment-level comparison
even when they fail attempt-outcome transfer. That failure prevents a general
trace-representation claim, but it does not show that candidate-level behavior
aggregates lack training-effect signal. For each candidate environment,
repeated starting-policy attempts produce behavior prevalence, variation,
recovery, and coverage measurements. An environment predictor then compares
existing Anarres measurements with and without the trace measurements under
complete-intervention holdouts.

The endpoints are candidate ordering, allocation regret, regression-event
calibration, uncertainty coverage, measurement cost, and the option not to
train. A trace representation is useful to Anarres only if it improves one of
these decisions on an unseen training intervention.

The first bridge audit examined the released SylloGym, coding,
customer-support, and Marin panels. Marin's Snowball turn-budget sweep is the
closest completed comparison: it has three candidate-specific step-zero
evaluations and three matched trained candidates. Its public records add only
loop-span count beyond the existing measurements, and that field is nonzero for
one of 299 step-zero records. One training decision also cannot supply a
complete-intervention development and test split. The study therefore abstains
rather than treating this panel as evidence for trace-aware selection. See
[`ENVIRONMENT_BRIDGE_AUDIT.md`](ENVIRONMENT_BRIDGE_AUDIT.md).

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

python scripts/qualify_wild_trajectory.py \
  /path/to/wild-trajectory/data/train-00000-of-00004.parquet \
  /path/to/wild-trajectory/data/train-00001-of-00004.parquet \
  /path/to/wild-trajectory/data/train-00002-of-00004.parquet \
  /path/to/wild-trajectory/data/train-00003-of-00004.parquet \
  --source-revision 4c48e7f26b6cacf925ad2663653ed49ca3292b8b \
  --output WILD_TRAJECTORY_QUALIFICATION.json

python scripts/wild_trace_study.py export \
  /path/to/wild-trajectory/data/train-00000-of-00004.parquet \
  /path/to/wild-trajectory/data/train-00001-of-00004.parquet \
  /path/to/wild-trajectory/data/train-00002-of-00004.parquet \
  /path/to/wild-trajectory/data/train-00003-of-00004.parquet \
  --landmark-step 8 \
  --output /tmp/anarres-wild-prefixes-step8.jsonl \
  --receipt WILD_PREFIX_EXPORT.json

uv run --group surrogate-test python scripts/wild_trace_study.py score \
  --input /tmp/anarres-wild-prefixes-step8.jsonl \
  --output CROSS_SOURCE_DEVELOPMENT_BASELINE.json

python scripts/wild_behavior_features.py qualify \
  --prefixes /tmp/anarres-wild-prefixes-step8.jsonl \
  --annotations /path/to/wild-trajectory-annotations/annotations.jsonl \
  --turns /path/to/wild-trajectory-annotations/turns.parquet \
  --source-revision 89f5888230b402f0cb4fbd1a9edb51962d960d39 \
  --output WILD_BEHAVIOR_ANNOTATION_QUALIFICATION.json

python scripts/wild_behavior_features.py enrich \
  --prefixes /tmp/anarres-wild-prefixes-step8.jsonl \
  --annotations /path/to/wild-trajectory-annotations/annotations.jsonl \
  --output /tmp/anarres-wild-prefixes-step8-abd.jsonl

uv run --group surrogate-test python scripts/wild_trace_study.py score \
  --input /tmp/anarres-wild-prefixes-step8-abd.jsonl \
  --output CROSS_SOURCE_BEHAVIOR_BASELINE.json

python scripts/audit_environment_bridge.py \
  --eval-records /path/to/turn-budget-sweep/publication/eval_records.csv \
  --selector-audit \
    experiments/surrogate-models/prospective-marin-rl-mixture-v1/SNOWBALL_TURN_BUDGET_SELECTOR_AUDIT.json \
  --output \
    experiments/agentic/trace-behavior-environment-prediction/ENVIRONMENT_BRIDGE_AUDIT.json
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
