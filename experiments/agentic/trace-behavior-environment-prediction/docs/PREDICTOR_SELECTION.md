# Selecting the next trace predictor

The next experiment predicts which candidate environment to train on. Attempt
outcomes contribute evidence to that decision.

## Decision target

For each size-matched candidate environment, Anarres will combine:

- readiness measured from repeated attempts by the starting model
- coverage of distinct actions, tool transitions, results, and confirmations
- target and task-family coverage
- verifier integrity, execution failures, and measurement cost

The prediction is the candidate ordering, target-level regression risk, and the
option not to train. Attempt success is an intermediate measurement.

## Methods considered

| Method | What it measures | Decision |
| --- | --- | --- |
| Observable behavior coverage | Which tool-use patterns and results appear in a candidate | Include in the first prospective candidate comparison. It is inexpensive, portable, and can be reconstructed from native traces. |
| Precog-RM | Whether a supported task's prefix is likely to succeed | Include as an optional learned-representation baseline after source-specific support attempts exist. Do not require it for ingestion or candidate construction. |
| Executable prefix values | Whether restarting from an intermediate state changes success probability | Use on a small causal audit set when the environment supports exact reconstruction. Do not infer this value from a judge label. |
| Process reward models | Whether individual steps appear correct | Keep as an optional diagnostic. A step score is not a training-utility estimate. |
| Hidden-state probes | Whether an open model's internal state contains outcome signal | Keep in a model-specific adapter. Do not make internal access a requirement for the public interface. |
| Forward-only or gradient-based data valuation | How candidate experience aligns with a target under a model | Add when the starting model and target permit a qualified forward or gradient pass. Compare it with the portable observable baseline rather than replacing it. |

This ladder avoids dependence on one model provider or compute platform. Native
events are always sufficient to run the portable condition. Model scores,
hidden states, gradients, and executable restarts are added only when the
source supports them.

## Precog-RM qualification

The checked-in Precog-RM aggregation path was run at revision
`6dab52861df38d3f47ea490f2064e7cff9664421`. It reproduced the released
within-task separability, few-shot, cross-model, cross-benchmark, architecture,
prefix-gating, and GRPO summaries from the authors' shipped per-task outputs and
run logs. The GRPO summary reports 10.1% fewer FLOPs at the conservative rolling
threshold with 35.6% mean pass@1, compared with 35.0% for the baseline. More
aggressive stopping saves more compute and loses more of the observed gain.

This qualifies Precog-RM as a real baseline under its support contract. It does
not show zero-shot transfer to a new task, and it does not show that the
representation predicts which environment will improve a model.

## First candidate-level test

STATE-Bench is the first qualified source for this comparison. Its pinned
customer-support training split contains 100 released trajectories. The
outcome-blind source audit found 716 tool calls across 11 tools and 144 behavior
tokens, including tool transitions, previews, confirmations, and returned
statuses. Held-out task definitions and outcomes were not read.

The trace-enriched candidate begins with the highest starting-model signal
density in each task family. It then adds the trajectory that contributes the
most new observable behavior until the family quota is filled. This is compared
with source-proportional, deterministic-random, static-difficulty, and
policy-relative candidates at the same size and under the same learning
operator.

The current portable measurement counts actions, tool transitions, results,
and confirmations. A multi-resolution condition may replace those counts with
frozen event, step, and behavior-segment features only after the representation
passes its fidelity and held-out behavior-discovery gate. Both conditions keep
the same candidate size, task-family quotas, starting model, and learning
operator. This isolates whether the richer trace view improves the environment
decision.

The trace-enriched candidate is a prospective hypothesis. It advances only if
it improves candidate ordering or allocation regret after measurement cost is
charged. Reproducing a strong attempt-level paper is not sufficient.

## Required controls

1. Keep all candidates size matched and preserve the same task-family quotas.
2. Freeze the starting model, learning operator, memberships, and prediction
   before held-out outcomes are opened.
3. Compare static-only, policy-relative, trace-enriched, and no-learning choices.
4. Report aggregate gain, target-level regressions, and uncertainty.
5. Use complete task-family or source holdouts for every learned development
   model.
6. Retain misses and decline to choose when the predicted advantage is smaller
   than uncertainty or measurement cost.
