# Predicting which Big Mochi RL mixture will work before training

Selecting an RL task mixture for Big Mochi is a budget-allocation problem. The
candidate mixtures are known before training, while their effects on model
performance are observed only after expensive matched runs. This proposal tests
whether measurements from the pre-RL starting checkpoint can predict
target-level gains, regressions, and looping well enough to inform that choice.

The experiment uses the outcomes of seven historical V5 mixtures as development
labels and reconstructs their pre-RL measurements on V5 SFT step 2100. It then
measures four prospective mixtures on the final Big Mochi starting checkpoint,
publishes forecasts before training, and tests them against matched runs. The
primary hypothesis is that model-relative measurements improve prediction over
static source composition. If the predictor does not pass its prespecified
gate, Anarres abstains from ranking the mixtures.

The experiment tests one decision:

> How should a fixed Big Mochi RL budget be allocated across the qualified
> task pool?

## Evidence supporting the experiment

Within the current Anarres record, Marin's public Grug pretraining study
provides the strongest evidence that mixture composition can support held-out
prediction. Marin developed the content-based surrogate in
[issue 7067](https://github.com/marin-community/marin/issues/7067). Anarres
extended the evaluation with repeated-run grouping, complete
mixture-construction-family holdouts, allocation regret, and target-level harm
analysis. In the
[released audit](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/GRUG_SWARM_BASELINE_RESULTS.json),
the content surrogate reached 66.7% pairwise ordering accuracy and 0.154
normalized allocation regret across held-out construction families. Allocation
regret measures the loss from selecting the predicted mixture instead of the
observed best. A training-fold mean reached 50.0% and 0.297. This is
retrospective pretraining evidence, not evidence that the same predictor
transfers to Mochi RL.

The same Grug study provides retrospective evidence for target-level harm
triage. Under complete construction-family holdout, the
[Anarres audit](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/GRUG_SWARM_RELATIVE_HARM_RESULTS.json)
reached 0.803 target-macro ROC AUC and 0.801 average precision for identifying
metrics that performed worse than the reference mixture. The targets are
correlated, only three reference runs are available, and the zero-margin labels
do not distinguish small changes from material regressions. The result
therefore motivates a prospective regression test without establishing
calibrated risk.

The public Mochi RL campaign shows why the predictor must be selective. Before
93 candidate outcomes were available, an Anarres source-overlap baseline
reached 47.6% pairwise ordering under complete-mixture holdout. It failed the
declared 50% advancement threshold, so the
[frozen decision](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE_V3.json)
retained the best completed candidate instead of ranking the unopened mixtures.
The Big Mochi experiment preserves this option to abstain when measurements are
invalid, unsupported, or insufficiently predictive.

A same-Mochi carry-forward baseline defines useful prediction targets but does
not validate the proposed method. It predicted 11 looping cases and 67 correct
answers for a later 128-task run, compared with 11 and 66 observed. The rule was
constructed after both runs were public, used no starting-checkpoint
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

These four policies define the candidate panel for this proposal. After Marin
publishes the qualified pool, each policy produces an immutable task manifest
that fixes task identities, source revisions, sampling probabilities, and a
content digest. Model, optimizer, rollout runtime, verifier, token budget,
stopping rules, seeds, checkpoint selection, and evaluation remain identical
across candidates. Only the task-mixture distribution changes.

Source qualification is shared across the panel. Tasks with unresolved grader,
runtime, or answer-contract defects are repaired or excluded before any policy
constructs a mixture. Marin's
[source-quality audit](https://github.com/marin-community/marin/issues/12694)
provides the current record for this gate.

## Predictor and advancement gate

Candidate construction and outcome prediction are separate parts of the
experiment. **Signal and coverage** is one prespecified rule for constructing a
mixture. The **Mochi probe model** forecasts target-level changes, regressions,
looping, and uncertainty for all four mixtures from measurements collected
before RL. An observed win for the Signal and coverage mixture would support
that construction rule, while forecast accuracy is scored against the frozen
target-level values and intervals.

The Mochi probe model is a compact structured model. Its inputs are
starting-policy success, within-group reward variation retained by the training
admission rule, the share of prompt groups that contribute usable variation,
generated-token cost, verifier and infrastructure validity, and coverage of
evaluation targets and capabilities that should not regress. The exact
estimator, preprocessing, regularization, interval construction, and support
calculation must be frozen before any prospective pilot outcome is available.

The predictor is evaluated with complete-mixture holdouts over the seven V5
development mixtures. It advances only if pairwise ordering exceeds 50%,
absolute error is lower than the campaign base-rate baseline, allocation regret
is lower than retaining the incumbent, and its measurement and support gates
pass. The 47.6% source-overlap model remains a baseline. The support gate checks
whether each Big Mochi candidate's normalized measurement vector lies within
the region covered by the V5 development mixtures. Failure of any gate produces
an abstention rather than a ranking.

## Prospective experiment

The experiment proceeds in seven stages:

1. **Freeze the decision.** Confirm the qualified task pool, starting
   checkpoint, four candidate manifests, training contract, target metrics,
   regression margins, seeds, and compute budget.
2. **Verify the measurement path.** Run a 64-attempt canary and check model and
   task identity, token accounting, verifier results, retained trajectories,
   and failure classification.
3. **Measure the starting checkpoints.** Reconstruct the development record on
   the V5 SFT step-2100 checkpoint, then measure the four prospective mixtures
   on the final Big Mochi starting checkpoint. Preserve task family,
   prompt-group identity, reward variation, generated tokens, verifier status,
   and infrastructure status without optimizer updates.
4. **Validate and freeze the forecast.** Fit the Mochi probe model and apply its
   advancement gate. Publish the expected target changes, regression risks,
   prediction intervals, loop-rate forecasts, and any decision to abstain
   before pilot outcomes are available.
5. **Estimate run-to-run variation.** Use a seed-variance estimate from earlier
   pilots with the same training and evaluation contract. If none exists, run
   the Marin baseline with a second seed. Freeze the resulting noise floor
   before interpreting candidate differences.
6. **Run matched pilots.** If the predictor passes its gate, compare the Marin
   baseline with the selected mixture under the same short-pilot contract. Run
   all four mixtures when the experiment will evaluate complete ordering and
   allocation regret.
7. **Score and decide.** Evaluate the claims supported by the completed design,
   together with total cost and the option not to train. If the pilot passes its
   gate, freeze a separate forecast for the full Big Mochi run.

Verifier failures, infrastructure failures, and incorrect task responses remain
separate outcomes throughout the experiment. Native capability results are
reported before any weighted summary.

## What each pilot design can establish

Each completed design supports a different claim:

| Completed design | Primary evaluation | Claim boundary |
| --- | --- | --- |
| Marin baseline and selected mixture | Target-level forecast error, prediction-interval coverage, regression calls, and loop-rate error relative to the frozen seed-noise estimate | One comparison does not establish the four-mixture ordering or allocation regret. A selected-mixture win supports the construction rule but does not establish forecast accuracy. |
| All four mixtures | The same target-level metrics plus complete mixture ordering and allocation regret | The result applies to this checkpoint, task pool, training contract, and compute budget. |
| Predictor abstains | Starting-checkpoint solve-rate bands, loop rates, per-source generated-token cost, and verifier and infrastructure failure rates | No candidate ranking or training-effect claim is made. |

## Initial compute scope

The measurement request is 9,024 generation-only attempts with no optimizer
updates. If the predictor passes its gate, the training request adds at least
two matched short pilots.

| Stage | Scope |
| --- | ---: |
| Canary | 64 attempts |
| V5 development measurements | 6,912 attempts across 26 source pools and seven completed mixtures |
| Big Mochi candidate measurements | 2,048 attempts across four candidate mixtures |

Anarres cannot currently serve or train the 535B Mochi checkpoint. Marin would
run the checkpoint-dependent stages on its infrastructure. The canary would
measure attempts per accelerator-hour before the remaining probes are
reserved.

The 6,912 development attempts use V5 SFT step 2100 because it is the only
identified Mochi checkpoint with seven matched mixture outcomes under one
campaign contract. They estimate the relationship between model-relative
measurements and later outcomes on that checkpoint. They do not establish that
the relationship transfers to the final Big Mochi starting checkpoint. The
2,048 candidate attempts therefore run directly on that final checkpoint. The
Mochi probe model may rank those candidates only when the support gate passes.
This restriction follows the observed Snowball-to-Mochi direction reversal,
which shows that a smaller or older model cannot determine the Mochi choice by
itself.

If the predictor passes its gate, the minimum training test compares the Marin
baseline with the selected mixture. This design requires a usable seed-variance
estimate from the same training and evaluation contract. If none exists, the
minimum adds an independent repeat of the baseline. Four candidate pilots are
required to test the full ordering and allocation regret. Pilot throughput and
failure rates determine the accelerator-hour estimate for any full run,
following Marin's
[Big Mochi launch plan](https://github.com/marin-community/marin/issues/12798).
No candidate difference is interpreted until the seed-variance estimate is
frozen.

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
baseline. If the predictor abstains, the measurements still provide
starting-checkpoint solve-rate bands, loop rates, per-source generated-token
cost, and verifier and infrastructure failure rates for the qualified pool.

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
- a seed-variance estimate from comparable pilots, or capacity for an
  independent repeat of the Marin baseline
- capacity for the canary, starting-checkpoint measurements, and the minimum
  matched candidate comparison.

This experiment will not delay Marin's pilot. Marin sets the launch cutoff. If
the forecast and its content digest are not frozen before that cutoff, Marin
proceeds on schedule and Anarres records an abstention for that round.

## Current status

The development evidence, prospective abstention, measurement contract, and
scoring path are public. The four policy definitions, predictor input contract,
and advancement gate are ready for technical review. Candidate manifests, the
exact estimator, interval and support calculations, and execution receipts will
be frozen after the qualified Big Mochi pool and pilot contract are confirmed
and before any prospective pilot outcome is available.

## Technical record

- [Candidate-policy proposal](BIG_MOCHI_CANDIDATE_POLICY_PROPOSAL.json)
- [Development evidence](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Grug mixture results](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/GRUG_SWARM_BASELINE_RESULTS.json)
- [Prospective Mochi abstention](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE_V3.json)

This proposal is based on Marin's public work and is intended as a starting
point for technical coordination.
