# Literature and design decisions

This note records why each part of the study exists and what the released
development evidence supports.

## Prefix outcome prediction

[EarlyEval](https://arxiv.org/abs/2609.02783) expands historical trajectories
into labeled prefixes and predicts success or failure from behavioral, textual,
and reference-solution features. Its released code fits transforms on training
data and checks task and model separation. Anarres uses it as a direct baseline
for prefix prediction. Its reported results show that calibrated early outcome
prediction can save 13% to 26% of execution cost while retaining 89% to 97%
decision accuracy on its evaluated tasks. The current Anarres implementation
adopts the transferable parts of its training procedure: every observed prefix,
equal total weight per trajectory, a task-disjoint validation split, fold-local
text transforms, boosted trees, and post-hoc calibration. It omits reference
solutions and benchmark-specific parsers, so it is a paper-aligned baseline,
not an EarlyEval reproduction.

[Divergent Paths](https://arxiv.org/abs/2610.19614) learns a representation of
paired actions and observations, then predicts an attempt's outcome using
labeled examples from the same new task. The released Precog-RM code uses
frozen text embeddings, a meta-learned transformer, and task-specific success
and failure prototypes. It reports strong within-task discrimination and
conservative early stopping, including a 10.1% reduction in training FLOPs in
one agent-training experiment with comparable downstream performance.

This information contract matters. Precog-RM is not a zero-shot predictor for
an arbitrary unseen task: it receives labeled support attempts from that task.
Its cross-domain ablations are also materially weaker than its supported
within-task results. The Anarres development comparison therefore reports
new-task prediction and task-supported prediction separately. The released
Precog-RM aggregation path has now been reproduced from the authors' shipped
per-task outputs and run logs. A full checkpoint-to-result recompute remains
separate. Precog-RM enters future comparisons only when its same-task support
requirement is met.

[Agentic Confidence Calibration](https://arxiv.org/abs/2601.15778) studies
whole-trajectory confidence across eight benchmarks. It finds that observable
process measurements can improve both calibration and discrimination, including
out-of-domain evaluation. Its full-trajectory setting is useful for deciding
whether a completed attempt should be trusted; it does not by itself establish
live prefix prediction because completion length and later events are then
available.

[Testing-Driven Reliability Audit of Trajectory-Based Early Outcome
Prediction](https://arxiv.org/abs/2609.25647) shows why calibration must be
tested on the exact target system. Most agent/head pairs in its frozen audit do
not show broad heterogeneity, but two target-specific pairs retain large
calibration errors after prior correction and robustness checks. Its
TerminalBench boundary test does not establish cross-benchmark replication.
Anarres therefore calibrates inside each development fold, reports probability
loss, and requires a target-specific abstention check before a predictor can
stop an attempt or guide an environment decision.

[Monitoring Web Agents Without Internal
Signals](https://arxiv.org/abs/2609.02057) separates macro features computed
from realized behavior from micro features computed through repeated black-box
queries. Its macro features include repetition, loops, errors, action diversity,
and reasoning length. It defines prefixes at observed execution steps and keeps
all prefixes from one task in the same fold. Its cross-category evaluation
motivates complete-group transfer tests rather than random trajectory splits.
It also evaluates stopping rules at fixed false-alarm budgets. This is preferable
to choosing a threshold from accuracy alone when stopping a useful attempt has
a different cost from continuing a doomed one.

## Behavior and failure representations

[On the Behavioral Traits of LLM Agents](https://arxiv.org/abs/2609.32776)
releases 27,803 ATIF trajectories and functional behavior annotations across
models, harnesses, sources, and task types. Its analysis removes task-type and
harness effects before testing whether behavior is stable within a model,
consistent across tasks, and distinguishable across models. Anarres uses this
as a cross-source representation baseline. Model-attributable traits are not
assumed to predict attempt outcomes or training effects; both require separate
held-out tests.

[Failure as a Process](https://arxiv.org/abs/2607.09510) shows that failure has
an onset, a lock-in point, and an observable surface point. The released corpus
contains multiple models and scaffolds on the same tasks, making it suitable for
the first public development baseline. The annotations are outcomes and audit
evidence, not predictor features. Its lock-in point is defined from the observed
continuation and is descriptive rather than a counterfactual point of no return.

[Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657)
develops a human-grounded taxonomy before scaling annotation with a model-based
judge. This motivates separating behavior proposal, behavior scoring, and
outcome prediction. A single model should not define a behavior and validate
its predictive value on the same records.

[AutoLibra](https://arxiv.org/abs/2505.02820) grounds open-ended feedback in
agent behavior, clusters related observations, and produces named evaluation
criteria. It motivates interpretable behavior induction, while the Anarres
protocol adds outcome blinding, grouped transfer, and incremental-value tests.

[Automata from Agent Traces](https://arxiv.org/abs/2608.23670) compresses
bounded tool-action alphabets into finite-state representations. Its results
show that structural features can predict failure but can also reflect the
harness more strongly than the model. This motivates both the structural
baseline and an explicit source, model, and scaffold leakage audit.

## Causal interpretation and intervention

[Executable Prefix Values for Locating Agent
Failures](https://arxiv.org/abs/2610.17633) estimates success probability by
restarting from reconstructed intermediate states. It finds that descriptive
first-error labels often do not identify the step that changes continuation
value. Anarres therefore treats behavior-outcome association as predictive
evidence. Causal claims require replay or another executed intervention.

[Language Models as AI Research World
Models](https://arxiv.org/abs/2610.12235) evaluates whether experimental
history helps predict intervention outcomes and allocate research budgets. It
supplies the closest high-level baseline for the Anarres bridge from trace
measurements to environment selection. Attempt prediction does not substitute
for this intervention-level evaluation. Trace measurements advance only if
they improve the ranking, regret, calibration, or abstention decision for an
unseen intervention. The paper also finds that adding real experimental
history can improve intervention ranking more than changing the model or its
reasoning effort. The immediate priority is therefore a trace-enriched archive
of qualified interventions, not a larger trace predictor.

## Trace interchange and fidelity

[ATIF](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md)
defines a JSON representation for messages, reasoning, tool calls,
observations, metrics, and nested agent trajectories. This study accepts ATIF
as a preferred source format when available. Its internal event table is a
derived analysis view and must retain a reconstruction path to the native trace.

The first source predates a common ATIF export. The adapter therefore reads its
released native step logs and preserves the source revision, run identity,
scaffold, model, task, and content digest. Future source adapters must meet the
same fidelity checks rather than flattening all sources into one lossy text
field.

## Long-trace representation

[Drain](https://jiemingzhu.github.io/pub/pjhe_icws2017.pdf) parses recurring
log structure with a fixed-depth tree. The
[Loghub-2.0 evaluation](https://arxiv.org/abs/2308.10828) shows that log parsing
must be tested on large, varied data and that rare events remain difficult.
These results motivate a deterministic parsed-event baseline, coverage by
source, and a separate audit of rare errors. Parsing is only the first level:
an event template does not identify the function of an agent step.

[ReasonFlux](https://arxiv.org/abs/2502.06772) represents mathematical
reasoning with a library of reusable thought templates and plans over template
sequences. The trace study uses a related hierarchy in the opposite direction:
it parses completed evidence upward into events, steps, and behavior segments.
ReasonFlux is therefore an architectural inspiration, not evidence that the
resulting trace view predicts agent outcomes.

[AgenticPPL](https://wenhaochai.com/blogs/agentic-ppl.html) reports that a small
set of command tokens whose likelihood changes after observing terminal output
can rank Terminal-Bench agents better than whole-trace perplexity. This
motivates a response-to-observation condition that preserves which output
preceded each action. Its public result is a model-ranking measurement, not an
environment-effect result, and it requires qualified forward passes through
the scoring model.

The development representation pilot found that reader-aware observation
reduction changes which events are explicit but did not clearly improve
behavior-question accuracy. The next experiment therefore compares linked
native, event, step, and segment views rather than optimizing summary wording.

## Reward inference

[GRACE](https://arxiv.org/abs/2510.02180) uses language models and evolutionary
search to recover executable reward functions from expert trajectories. It is
a useful later baseline for non-verifiable domains. Reward inference is not in
the first benchmark because inverse reinforcement learning requires assumptions
about expertise, state, action, and environment dynamics. A recovered reward
must be evaluated through a new intervention before it can guide environment
selection.

## Data valuation

[LoGra](https://arxiv.org/abs/2405.13954) approximates training-data influence
with low-rank gradient projections. [For-Value](https://arxiv.org/abs/2508.10180)
uses forward-pass representation and prediction errors to estimate data value
without backpropagating through every candidate example. [Targeted Instruction
Selection](https://arxiv.org/abs/2602.14696) compares several example
representations and finds that gradient-based similarity most consistently
tracks downstream benefit in its evaluated setting.

These methods add a model- and target-conditioned view that source metadata
cannot provide. They are useful optional baselines when Anarres can run a
qualified forward or gradient pass through the starting model. They are not the
portable default: proprietary models may not expose internals, and example
value still must be tested against a held-out matched training intervention.

## Design conclusions

1. Use native traces as evidence and a small common event view for comparison.
2. Remove direct outcomes before representation or behavior scoring.
3. Retain source, model, scaffold, task family, and harness only for grouped
   evaluation and leakage audits.
4. Use fixed observed-step landmarks for live prediction; final-length fractions
   are post-hoc diagnostics only.
5. Compare discovered behaviors with strong surface and structural baselines.
6. Prefer log loss and Brier score to AUROC when forecasts will guide decisions.
7. Report grouped uncertainty intervals, calibration, and abstention.
8. Require an environment-level intervention test before claiming value for
   post-training selection or automated environment design.
9. State whether labeled support attempts from the target task are available.
   Keep that setting separate from new-task transfer.
10. Treat early stopping as a decision problem with asymmetric costs. Binary
    classification metrics are supporting evidence.
11. Use executable restart values when the claim concerns where a failure became
    irreversible; an outcome predictor alone cannot identify that point.
12. Compare portable observable evidence with forward- or gradient-based data
    valuation when model access permits it; do not assume either transfers to a
    new model or target without a grouped test.
13. Evaluate long-trace representations at a matched reading budget and retain
    native step identifiers for every higher-level feature.
14. Treat parsed events, typed steps, and behavior segments as separate views.
    advancement at one level does not validate the next.

## Recommended model ladder

The literature supports a staged comparison rather than one universal trace
model:

1. **Outcome-rate baseline:** the training-fold outcome rate tests calibration
   without trace inputs.
2. **Observable process baseline:** boosted trees over actions, observations,
   errors, repetition, checks, and fold-local text features test new-task
   transfer at low cost.
3. **Task-supported representation:** Precog-RM tests whether labeled attempts
   from a new task are sufficient for useful early prediction.
4. **Executable continuation value:** restart experiments test whether an
   observed prefix changes the probability of eventual success.
5. **Environment-effect model:** aggregate prediction-time traces by candidate
   environment and test whether they improve ordering, regression forecasts,
   or allocation regret on a held-out training intervention.

Only the fifth stage answers the central Anarres question. Earlier stages test
whether the trace representation is technically sound and identify the support
needed to use it.
