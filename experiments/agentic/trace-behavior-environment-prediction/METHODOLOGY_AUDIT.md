# Methodology audit

This audit compares the study with the released papers, source code, and data
that motivate it. It distinguishes reproductions from new analyses and records
the evidence each source can support.

## Questions that must remain separate

Four prediction targets appear in the trace literature:

1. **Attempt outcome:** predict the final result from information observed by a
   fixed execution landmark.
2. **Prefix risk:** predict whether an observed prefix has crossed a descriptive
   failure boundary.
3. **Continuation value:** estimate the probability of success when the policy
   continues from an executable intermediate state.
4. **Environment effect:** predict how training on an environment will change a
   model's held-out performance.

The current development baseline addresses only the first target. A good
attempt-outcome predictor does not establish a causal failure point or predict a
training effect.

## Source audit

### Failure as a Process

Audited revision:
`d80f527918762bdb2dc0c6746964d908198ee10b`.

The released validator reproduces 1,794 analyzed trajectories, including 1,184
failures and 610 successes, with no annotation-invariant violations. The
released corpus statistics reproduce 89 tasks, 63,276 steps, a median of 22
steps, and a 28% silent-failure rate among failed runs.

The upstream filtering audit starts from 1,869 intended
task-scaffold-model combinations. Nine trajectories are missing, 66 released
trajectories have no usable outcome, and 1,794 enter the analysis. Six analyzed
failures have no native `is_resolved` value and receive their outcome from the
annotation file. This study follows that published boundary and records the
six overrides explicitly.

The released summaries do not contain a uniform timeout or abnormal-termination
field. The 66 runs without outcomes therefore cannot be divided reliably into
infrastructure failures and other missing verdicts. They remain excluded. They
are not counted as task failures.

The paper's `t_commit` label is descriptive: it marks the earliest point after
which the agent does not meaningfully revisit the failing decision in the
observed continuation. A counterfactual point of no return would require
executing alternative continuations. The released oracle experiment samples
prefixes relative to `t_commit`; that supports descriptive failure monitoring.
Live attempt-outcome prediction requires a prefix rule available during a run.

The upstream sample builder and request builder reproduce from the pinned
release. They select 300 failed and 300 passing trajectories, construct 2,659
prefix labels, and build 2,659 calibrated requests with task requirements. The
sample contains 84 silent failures and covers all 21 scaffold-model cells.

The released aggregate result files report 71.9% precision and 28.8% recall for
the calibrated monitor with task requirements, and 86.1% agreement within two
steps of `t_commit` when the monitor emits a decisive step. The release omits
the raw model responses consumed by the scorer. Those aggregate metrics are
therefore recorded as released results rather than independently reproduced
scores. [`UPSTREAM_T_COMMIT_AUDIT.json`](UPSTREAM_T_COMMIT_AUDIT.json) records
the reconstructed artifact hashes and missing inputs.

### EarlyEval

Audited code revision:
`7fd1a8e5b755e1f7ab642bcae77473b53e2bf1d0`.

EarlyEval uses substantially richer process features than the current Anarres
baseline. Its released feature pipeline includes cumulative tool and test
counts, first-event times, time since recent events, error types, repeated
actions, reasoning and assistant-content features, and text features. It fits
feature transforms on training data and includes task-disjoint and model-holdout
checks.

The current Anarres structural condition is therefore a small transparent
baseline, not a reproduction of EarlyEval. A later comparison must either run
the released EarlyEval pipeline on a compatible source or implement and test a
clearly named adapter for the same feature contract.

### Observable trajectory monitoring

[Monitoring Web Agents Without Internal
Signals](https://arxiv.org/abs/2609.02057) defines a prefix after an observed
action and its returned environment feedback. Its predictors use only events
available through that step. It evaluates task-grouped folds and normalizes
cumulative counts by observed prefix length.

Its prefix-risk labels use the first critical error that remains uncorrected in
the observed continuation. Those labels depend on later events, but the
predictor features do not. This distinction is sound for supervised monitoring
and must be stated whenever those labels are used. The paper also reports human
and repeated-judge agreement; any Anarres behavior scorer needs an analogous
reliability check before its scores can support a claim.

### Automata from Agent Traces

[Automata from Agent Traces](https://arxiv.org/abs/2608.23670) maps native
messages to a bounded activity alphabet, builds a directly-follows automaton,
and derives structural features from state visits and transitions. It reports
length-only ablations, held-out failure prediction, cross-model transfer, and
online monitoring. It also finds that topology often reflects the harness.

Anarres now includes a paper-based reimplementation with a deterministic
eight-activity alphabet, transition and state features, a length-controlled
surface condition, and grouped evaluation. No executable upstream
implementation was identified, so the result is not called a reproduction.

### Executable prefix values

[Executable Prefix Values for Locating Agent
Failures](https://arxiv.org/abs/2610.17633) restarts agents from reconstructed
intermediate states and estimates continuation success. It shows that
descriptive first-error labels often identify symptoms rather than the step that
changes continuation value. Anarres therefore treats `t_commit`, taxonomy
labels, and discovered behaviors as observational. Causal language requires an
executed restart, replay, environment edit, or training intervention.

### MAST

Audited repository revision:
`a70542e541b2104ef8fcd785778179e173fb8d70`.

The repository releases heterogeneous native traces, taxonomy definitions, an
LLM-judge notebook, and links to separate Hugging Face datasets. MAST is useful
for testing whether a behavior scorer recognizes established failure modes in
multi-agent traces. Admission as a prediction source requires a pinned dataset
artifact, taxonomy version, record identity, outcome field, license, and
duplicate policy. Taxonomy labels alone provide neither an attempt outcome nor
a post-training effect.

## Correction to the first baseline

The first implementation sampled a fixed fraction of each completed trajectory.
That requires final trajectory length, which is unavailable during execution.
The content features were outcome-blind, but the sampling rule was not valid for
a live forecast.

The claim-bearing development baseline now uses fixed observed-step landmarks:
1, 2, 4, 8, and 16. At each landmark, the population contains only attempts
still active at that step. Runs that already ended are reported separately.
Fractions of final length remain only as post-hoc sensitivity analyses.

At the eight-step landmark, 1,569 attempts remain active. Adding the current
structural features worsens task-held-out log loss by 0.017. The task-clustered
95% bootstrap interval is [-0.039, 0.001]. The features improve complete-model
holdout log loss by 0.002, but its interval [-0.012, 0.016] includes zero. The
baseline does not pass the transfer gate.

The state-transition reimplementation is more informative but still fails the
transfer gate. At step eight, it improves log loss by 0.004 under complete-model
holdout and 0.016 under complete-scaffold holdout. It worsens complete-task
holdout by 0.018, with a task-clustered 95% interval of [-0.033, -0.004]. At
step 16, the scaffold improvement is 0.069 with an interval of [0.017, 0.115],
while the task improvement is 0.006 with an interval of [-0.010, 0.022]. This
pattern is consistent with the paper's warning that trace topology can reflect
the harness. The evidence supports model- and harness-specific structure only.

The paper's class-weighted sparse classifier is retained as a ranking
sensitivity analysis. It modestly improves AUROC on model and scaffold holdouts
but degrades log loss and calibration. The primary state-transition comparison
therefore uses an unweighted sparse classifier and evaluates probability loss.

## What the present evidence supports

- The released source and its analyzed population are reproducible.
- Fixed-step trace extraction is deterministic and avoids final-length leakage.
- Generic action counts are not sufficient for transferable outcome prediction
  on this source.
- The richer state-transition representation captures model- and
  scaffold-specific signal but does not transfer to unseen tasks.
- The result does not test discovered behaviors, cross-source transfer,
  continuation value, or environment-effect prediction.

## Next experiments

The next work should reduce uncertainty in this order:

1. Obtain or regenerate the released oracle responses, then rerun the pinned
   scorer against the reconstructed 2,659-prefix sample. This closes the
   remaining `t_commit` reproduction gap.
2. Qualify a second source from another domain with native outcomes and complete
   execution metadata. Cross-source transfer is required before a general trace
   representation can advance.
3. Freeze behavior discovery on development sources, measure scorer agreement,
   and evaluate on untouched task, model, scaffold, and source groups.
4. Aggregate only qualified trace measurements at the environment level and
   test whether they improve prediction of a held-out training intervention.

Repeated black-box Micro features, LLM-discovered behaviors, inverse reward
models, and restart experiments remain useful extensions. They are not the next
bet until the cheaper released baselines and source-transfer test are complete.
