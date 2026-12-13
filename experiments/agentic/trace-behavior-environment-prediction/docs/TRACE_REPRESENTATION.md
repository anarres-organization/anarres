# Representing long agent traces

The trace representation should help a reader find behavior without breaking
the link to the original evidence. Shorter text is not the objective by itself.

Agent traces can be too long for reliable inspection. In the first development
sample, the median attempt contained 67,000 characters, the 90th percentile
contained 387,000, and the longest contained 3.75 million. Tool observations
of at least 5,000 characters accounted for 72% of the text.

## First development result

Four conditions reduced long observations from 140 attempts for one task:

1. deterministic extraction of boundaries, paths, identifiers, and errors
2. model reduction with a general instruction to preserve facts
3. model reduction told that a reader would study behavior
4. model reduction given structured questions about status, errors,
   repetition, truncation, size, and notable events

All conditions targeted 10% of the original observation text. The structured
condition preserved explicit status values in 95% of the tested observations
and surfaced 180 notable events, compared with 20 for deterministic extraction.
It also introduced 33 literals that were absent from the source. Deterministic
extraction introduced none.

On 40 attempts, the full trace reached 0.800 accuracy on content questions and
0.675 on behavior questions. The four reduced views reached 0.735 to 0.754 on
content and 0.705 to 0.730 on behavior. The behavior differences were not
distinguishable in this sample.

This result does not show that one reduction method is better. It shows that
observation reduction alone is an insufficient representation test. A useful
view must preserve evidence and help a reader recover behavior that matters for
the downstream decision.

## Abstraction ladder

The next experiment builds four linked views of each completed trace:

| View | Unit | Examples |
| --- | --- | --- |
| Native evidence | Original action or observation | command, tool response, file content |
| Parsed event | Repeated structure with variable fields separated | test result, stack trace, truncation notice |
| Typed step | Action and result interpreted together | inspect file, run tests, repair failure |
| Behavior segment | Consecutive steps with one function | diagnose, implement, verify, repeat failed approach |

Every parsed event, typed step, and behavior segment retains the identifiers of
the native steps it summarizes. A reader can therefore inspect the original
evidence, and reconstruction checks can detect dropped or altered facts.

The libraries are learned from development traces and then frozen:

- event templates for recurring output structures
- action signatures for common tool operations
- output types for recognizable results
- step types that combine an action with its result
- segment types that group related steps

The first implementation is deterministic and corpus-derived. Learned
representations may enter as comparison conditions, but the portable path does
not require a particular model provider.

## Evaluation

The representation experiment answers two questions in order.

### 1. Does the view help behavior discovery?

At a matched reading budget, compare each view on:

- coverage of human-verified content and behavior questions
- preservation of status values, identifiers, paths, and errors
- unsupported facts
- agreement between independent behavior scorers
- outcome prediction beyond task-only and surface-feature baselines
- source, model, and harness leakage

The comparison leaves complete tasks and trace sources out of fitting. A view
advances only if it improves behavior discovery or calibrated outcome
prediction without weakening fidelity.

### 2. Do the discovered behaviors help choose an environment?

For each candidate environment, Anarres measures how often the starting model
exhibits the frozen behavior features, where they occur, and which task families
they cover. Those aggregates enter the existing candidate comparison alongside
readiness and static task information.

Predictions are frozen before matched training outcomes are opened. The test
scores candidate ordering, allocation regret, localized regressions,
uncertainty, measurement cost, and the option not to train.

This is the environment-effect crossover test. A feature can predict whether
one attempt succeeds and still be useless for choosing training data. It
becomes Anarres evidence only when it improves an environment decision on an
unseen training intervention.

## Claim boundary

The current evidence comes from one task and evaluates completed-trace reading.
It does not establish transfer to new tasks, early stopping, causal behavior
effects, or post-training utility. Higher trace views remain hypotheses until
they pass the two evaluation stages above.
