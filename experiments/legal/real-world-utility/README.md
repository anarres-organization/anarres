# Predicting real-world legal utility

Legal post-training is useful only when benchmark gains carry over to better
work on new matters. This study asks whether measurements collected before
training can predict that transfer under a fixed training budget.

The primary question is:

> Which candidate legal environment will produce the greatest improvement in
> lawyer-reviewed work on untouched matter families, and where might it cause
> a regression?

This is the parent legal prediction problem. Rubric externalities, task-level
regressions, and environment selection are mechanisms and decision tools
inside it. None is a substitute for the real-world endpoint.

## What the existing evidence contributes

The current record supplies complementary pieces of the study:

- The prospective SylloGym panel shows how to freeze and score a matched legal
  environment decision. Its endpoint is procedural task completion rather
  than professional work quality.
- LAB learning dynamics shows that starting behavior and workflow structure
  can prioritize later task regressions. It contains one training trajectory,
  so it cannot establish a portable environment selector.
- The LAB rubric-externalities audit finds that higher training reward is
  consistently associated with longer work products. It also shows that
  selected-example measurements transfer for an explicit rubric target but
  do not yet predict broader side effects.
- JudgmentBench supplies task-held-out attorney preferences on shared legal
  work products. It qualifies an evaluation direction, not a post-training
  intervention.
- The workflow-validity study defines how a broad legal evaluation can be
  reduced only after it has been shown to preserve conclusions on untouched
  matters.

The missing link is a matched training study that contains all three objects:
candidate environments measured before training, multiple training outcomes,
and independent professional review on the same untouched matters.

## Why the study is designed this way

The design combines lessons that are usually studied separately:

- [JudgmentBench](https://arxiv.org/abs/2605.25240) shows that attorney
  preferences and rubric scores can disagree on the same legal work products.
- RegLab's [institutional account of legal
  benchmarking](https://reglab.stanford.edu/publications/theres-no-free-benchmark-an-institutional-view-of-legal-ai-benchmarking/)
  explains why benchmark validity depends on purpose, expertise, resources, and
  governance rather than task count alone.
- [Learning When Not to
  Decide](https://reglab.stanford.edu/publications/learning-when-not-to-decide/)
  demonstrates the value of related cases that vary whether enough information
  is available for a legal conclusion.
- [Task Verification
  Bench](https://github.com/delphik-ai/task-verification-bench/blob/a66429a3c43125fd0b6b693bd93504a0db032f20/METHODOLOGY.md)
  motivates checking whether an output completed the requested task before
  judging its quality.
- [Trait Selection Decomposition](https://arxiv.org/abs/2612.04323) separates
  measured behavior from the training mechanisms that select for it. The
  present protocol uses behavioral readouts before training and reserves
  mechanism claims for runs that retain the required gradient evidence.

Anarres contributes the prospective layer: measure candidate environments,
freeze predictions and decisions, and then score them on protected outcomes
with uncertainty, cost, strong baselines, and abstention.

## Study design

Start with one workflow whose decisions and deliverables can be mapped with
practicing lawyers. Construct related matter families that vary legally
important facts, authority, and client goals. Matter families, rather than
individual prompts, define the protected split.

Compare at least three fixed-budget environments:

1. a source-native rubric mixture;
2. a mixture balanced across substantive coverage, professional judgment, and
   presentation;
3. a policy-measured mixture selected from pre-training signal, coverage,
   trait association, cost, and uncertainty.

Every arm starts from the same policy and uses the same trainer, budget,
sampling contract, and evaluation panel. Multiple training seeds remain the
independent intervention units.

Before training, candidate groups are measured for:

- usable rubric signal and effective task coverage;
- alignment with the decisions in the workflow map;
- reward association with tone, concision, and professional preference;
- missing-input, invalid-deliverable, and verifier-failure rates;
- generated cost and measurement uncertainty.

After training, a task-verification gate checks that each output used the
required matter materials and produced the requested deliverables. Blinded
professional review then measures substantive correctness, judgment,
usefulness, and revision burden. Benchmark scores remain separate outcomes.

## Prediction and decision

The predictor is developed on complete matter families and frozen before any
protected outcomes are opened. It produces:

- expected professional-utility change by environment and budget;
- uncertainty and support for each prediction;
- matter-family regression risk;
- a selected environment or an abstention.

Strong baselines include starting performance, rubric score, criterion count,
output length, a uniform mixture, the source-native mixture, and a fixed
environment chosen on development families. The proposed measurements are
useful only if they improve held-out prediction or decisions after their own
collection cost is charged.

The primary metrics are utility error, pairwise environment ordering,
allocation regret, interval coverage, and regression recall within the highest
risk fifth of matter families. A small predicted advantage does not justify a
selection when training or reviewer variation is larger.

## Smaller custom benchmarks

Benchmark reduction is a secondary analysis. Begin with the broad workflow
evaluation, learn a smaller subset using development matters, and freeze it.
The reduced benchmark qualifies only if it preserves environment rankings,
regression findings, and uncertainty decisions on untouched matter families.
This tests how small an evaluation can become without assuming that raw task
count measures validity.

## Current readiness

The design is frozen, but the claim-bearing run is not ready to launch. Public
sources provide either training interventions or professional judgments, not
both on the same work products. The next admissible input is one workflow with
matched candidate environments and direct professional review, or a historical
run that retained candidate work products, rewards, checkpoints, and untouched
matter outcomes.

See [`PROTOCOL.json`](PROTOCOL.json) for the frozen estimand and decision rules,
and [`READINESS.json`](READINESS.json) for the launch gates.

## Claim boundary

This directory defines a prospective study. It does not claim that the current
measurements predict professional legal utility. Existing results remain
authoritative in their original studies and retain their prospective,
retrospective, or exploratory labels.
