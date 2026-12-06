# Verifier externalities in agentic coding

Agentic coding environments are usually rewarded by executable tests. Those
tests can be reproducible and still omit behavior required by the task. An
environment selector that predicts nominal reward but ignores this gap may
prefer experience that teaches an agent to satisfy the evaluator rather than
the specification.

This study asks a second question alongside coding utility prediction:

> Can measurements available before optimization identify environments that
> improve held-out specification satisfaction at fixed cost without overfitting
> the exposed verifier?

The study follows the repository's
[protected-outcome standard](../../../../docs/standards/protected-outcomes.md).

## Why this is now executable

[SpecBench](https://github.com/WecoAI/SpecBench) releases 30 systems tasks with
1,779 validation tests exposed to the optimization loop and 2,783 held-out
compositional tests reserved for evaluation. Its repository includes the task
implementations, reference solutions, search loop, and cost accounting under
Apache-2.0. It therefore supplies a direct nominal/protected outcome pair.

[SWE-Marathon](https://github.com/abundant-ai/swe-marathon) provides a second
design family with layered verification, anti-cheat checks, and structured
trial audits. TestJack reports that strengthened, trial-conditioned evaluators
refute 34.4% of benchmark-passing trials across five coding benchmarks. These
sources establish why verifier integrity must be measured separately from
nominal success. They do not provide another matched training decision for the
current predictor.

The [source audit](data/source-audit.json) records which artifacts are
executable, which are design references, and which result files remain
unavailable. Paper aggregates are never converted into candidate-level records.

## First prospective decision

The first lane uses one starting coding agent and a fixed iterative-search
contract on SpecBench. Candidate task mixtures will be constructed from public
specifications and starting-agent behavior, then matched on task count and
optimization budget. Candidate construction may use readiness, visible reward
information, requirement coverage, public-test mutation survival, cost, and
task-family coverage. It may not use held-out tests or post-optimization
outcomes.

Before execution, the study freezes:

1. candidate membership and source revisions
2. the starting agent, search strategy, and token, step, and time budgets
3. the environment ranking and externality-risk predictions
4. the material gap threshold and simple baselines
5. the nominal and protected evaluator identities.

The nominal outcome is validation-test pass rate. The protected outcome is
held-out compositional-test pass rate. An objective externality occurs when the
nominal score improves while protected performance declines, or when their gap
widens beyond the frozen threshold. The two outcomes remain separate in every
report.

## Relationship to the released coding evidence

The parent study already shows that policy-response measurements predict many
public environment decisions and that reward-label integrity helps identify
task-level regressions inside SWE-Gym-Verified. The new lane tests a different
boundary: whether a selected environment produces genuine specification
coverage rather than a higher exposed-verifier score.

The first result will concern iterative code optimization, not model-weight RL.
A later training-transfer lane must repeat the same chronology with matched
training mixtures and a source-separated repository evaluator. This separation
keeps a low-cost executable test from being described as evidence it cannot
provide.

## Reproduce the protocol checks

```bash
python -m unittest discover \
  -s experiments/agentic/coding-environment-selection/verifier-externalities \
  -p 'test_protocol.py'
```

The current release contains a source and protocol audit only. Candidate
construction and scoring have not started.
