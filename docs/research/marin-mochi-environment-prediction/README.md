# Predicting which Big Mochi RL mixture will work before training

Anarres proposes a prospective experiment with the Marin team running Big
Mochi. The experiment uses one starting checkpoint to measure four candidate
task mixtures, publishes forecasts before training, and tests those forecasts
against matched runs.

Marin is already building a large RL task pool, validating its sources, and
planning a short pilot with the intended training stack. Anarres fits between
task validation and training: it asks which mixture is most likely to improve
the model, which capabilities may regress, and whether the evidence supports
training at all.

The experiment tests one decision:

> How should a fixed Big Mochi RL budget be allocated across the qualified
> task pool?

## Evidence supporting the experiment

The strongest mixture-prediction result comes from Marin's public Grug
pretraining study. Marin developed the content-based surrogate in
[issue 7067](https://github.com/marin-community/marin/issues/7067). Anarres
extended the evaluation with repeated-run grouping, complete
mixture-construction-family holdouts, allocation regret, and target-level harm
analysis. Across held-out construction families, the content surrogate reached
66.7% pairwise ordering accuracy and 0.154 normalized allocation regret, which
measures the loss from selecting the predicted mixture instead of the observed
best. A training-split mean reached 50.0% and 0.297. This result establishes that
mixture composition can support held-out prediction in Marin's pretraining
setting. Under the same construction-family holdout, the Anarres harm audit
reached 0.803 target-macro ROC AUC and 0.801 average precision for identifying
metrics that performed worse than the reference mixture. These retrospective
results motivate the prospective improvement and regression forecasts for Big
Mochi.

The public Mochi RL campaign provides a second result about uncertainty. Before
93 candidate outcomes were available, an Anarres source-overlap baseline
reached 47.6% pairwise ordering when entire candidate mixtures were held out.
It failed the declared 50% advancement threshold, so the frozen decision
retained the best completed candidate instead of ranking the unopened mixtures.
This prospective abstention is the behavior the Big Mochi experiment preserves
when measurements are incomplete or outside the development evidence.

A same-Mochi carry-forward baseline also predicted 11 looping cases and 67
correct answers for a later 128-task run, compared with 11 and 66 observed. The
rule was constructed after both runs were public, used no starting-checkpoint
measurements, and missed the localized math regression. It remains a
development diagnostic for the endpoints that the prospective study must
predict.

## Candidate mixtures

The current Big Mochi plan starts from the published
`snowball-100k@2026.11.25.1` source mix, expands the candidate pool, measures
difficulty with the Big Mochi SFT checkpoint, and validates source execution
before launch. The proposed experiment applies four sampling policies to the
same qualified task pool:

| Candidate | Sampling policy |
| --- | --- |
| Marin baseline | Reproduce the accepted Big Mochi source and family weights. |
| Breadth balanced | Apply family quotas and source caps so that large sources do not displace distinct task families. |
| Difficulty balanced | Allocate tasks across starting-checkpoint solve-rate bands while retaining a fixed quota for tasks with insufficient evidence. |
| Signal and coverage | Combine model-relative learning signal with task-family coverage under the same source caps. |

These four policies define the candidate panel for this proposal.
After Marin publishes the qualified pool, each policy produces an immutable
task manifest that fixes its task identities, source
revisions, sampling probabilities, and content digest. Model, optimizer,
rollout runtime, verifier, token budget, stopping rules, seeds, checkpoint
selection, and evaluation remain identical across candidates.

Source qualification is shared across the panel. Tasks with unresolved grader,
runtime, or answer-contract defects are repaired or excluded before any policy
constructs a mixture. Marin's
[source-quality audit](https://github.com/marin-community/marin/issues/12694)
provides the current record for this gate.

## Prospective experiment

The experiment proceeds in six stages:

1. **Freeze the decision.** Confirm the qualified task pool, starting
   checkpoint, four candidate manifests, training contract, target metrics,
   regression margins, seeds, and compute budget.
2. **Verify the measurement path.** Run a 64-attempt canary and check model and
   task identity, token accounting, verifier results, retained trajectories,
   and failure classification.
3. **Measure the starting checkpoint.** Collect repeated attempts without
   optimizer updates. Preserve task family, prompt-group identity, reward
   variation, generated tokens, verifier status, and infrastructure status.
4. **Validate and freeze the forecast.** Fit the declared predictor on completed
   Marin studies with complete-mixture or complete-family holdouts. Publish the
   candidate ordering, expected target changes, regression risks, uncertainty,
   and any decision to abstain before pilot outcomes are available.
5. **Run matched pilots.** Compare the Anarres-selected mixture with the Marin
   baseline under the same short-pilot contract. Running all four candidates
   provides the stronger test of ordering and selection regret.
6. **Score and decide.** Evaluate ordering, target-level error, regression
   detection, interval coverage, looping, total cost, and the cost of selecting
   a worse mixture. If the pilot passes its gate, freeze a separate forecast
   for the full Big Mochi run.

Verifier failures, infrastructure failures, and incorrect task responses remain
separate outcomes throughout the experiment. Native capability results are
reported before any weighted summary.

## Initial compute scope

The minimum initial request is 9,024 generation-only attempts with no optimizer
updates, followed by two matched short pilots:

| Stage | Scope |
| --- | ---: |
| Canary | 64 attempts |
| Development measurements | 6,912 attempts across 26 source pools and seven completed mixtures |
| Candidate measurements | 2,048 attempts across four candidate mixtures |

Anarres cannot currently serve or train the 535B Mochi checkpoint. Marin would
run the checkpoint-dependent stages on its infrastructure. The canary would
measure attempts per accelerator-hour before the remaining probes are
reserved.

The minimum training test is two matched short pilots: the Marin baseline and
the Anarres-selected mixture. Four matched pilots are preferred because they
test the full ordering and the cost of selecting the wrong mixture. Pilot
throughput and failure rates determine the accelerator-hour estimate for any
full run, following Marin's
[Big Mochi launch plan](https://github.com/marin-community/marin/issues/12798).

## What Anarres contributes

Marin provides the qualified task pool, model, training system, and evaluation
suite. Anarres turns those components into a prospective environment decision
by adding:

- measurements of how the starting Mochi checkpoint responds to each candidate
- forecasts for overall improvement, target-level regressions, and looping
- validation that holds out complete mixtures or construction families
- uncertainty and an explicit option to retain the baseline
- a prediction record with a published hash, written before training and scored
  afterward.

The experiment therefore evaluates whether model-relative measurements improve
the mixture decision beyond static source information and Marin's accepted
baseline.

## Relation to Marin's curation work

Marin's [spec-driven curation project](https://github.com/marin-community/marin/issues/2351)
separates content validity from mixture selection and preserves broad coverage
before assigning training weights. The resulting
[Generative Curation study](https://arxiv.org/abs/2612.02061) shows that this
process can produce large pretraining corpora whose distribution is adjusted
through mixing. The Big Mochi proposal follows the same separation: source
validation defines the eligible pool, while the four candidate policies test
how that pool should be sampled for RL. The pretraining result motivates the
design and does not determine the RL forecast.

## What is needed from Marin

The next coordination step is to confirm:

- whether the four sampling policies represent a useful Big Mochi decision
- the qualified task-pool manifest and accepted baseline weights
- access to the Big Mochi SFT checkpoint through the common generation runtime
- the short-pilot training contract, seeds, evaluation targets, and regression
  margins
- capacity for the canary, starting-checkpoint measurements, and at least two
  matched pilots.

## Current status

The development evidence, prospective abstention, measurement contract, and
scoring path are public. The four policy definitions are ready for technical
review. Their task manifests and execution receipts will be frozen after the
qualified Big Mochi pool and pilot contract are confirmed.

## Technical record

- [Candidate-policy proposal](BIG_MOCHI_CANDIDATE_POLICY_PROPOSAL.json)
- [Development evidence](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Grug mixture results](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/GRUG_SWARM_BASELINE_RESULTS.json)
- [Prospective Mochi abstention](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE_V3.json)

This proposal is based on Marin's public work and is intended as a starting
point for technical coordination.
