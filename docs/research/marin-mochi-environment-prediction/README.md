# Predicting Mochi RL environment outcomes before training

Anarres proposes a prospective experiment with the Marin team running Mochi
post-training. The experiment asks whether measurements from one fixed Mochi
checkpoint can predict which of four RL task mixtures will improve the model,
where performance may regress, and when the evidence is too weak to recommend
training.

Marin already provides the model, RL sources, training system, and evaluation
suite. Anarres adds a decision test around that system. It measures how the
starting checkpoint interacts with the candidate task mixtures, publishes
forecasts before training, and scores those forecasts against matched runs.

The experiment tests one decision:

> Which RL task mixture should be used for the next bounded Mochi run?

## Evidence supporting the experiment

The strongest current result comes from Marin's public Grug pretraining-mixture
study. Marin introduced the content-based prediction method in
[issue 7067](https://github.com/marin-community/marin/issues/7067). Anarres
extended its evaluation by keeping repeated runs of the same mixture together,
holding out complete mixture-construction families, and measuring selection
error and target-level harm. Across held-out construction families, its mean
pairwise ordering accuracy was 66.7%, compared with 50.0% for the training-fold
mean. Its normalized allocation regret was 0.154, compared with 0.297 for that
baseline. These are pretraining-mixture results, not evidence that the same
method will predict Mochi RL outcomes.

The second result tests when not to make a prediction. Before outcomes opened
for 93 candidates in Marin's Mochi RL data campaign, Anarres evaluated a public
source-overlap baseline. It achieved 47.6% pairwise ordering under
complete-candidate holdouts and failed its 50% advancement requirement. The
frozen decision therefore abstained from ranking the unopened candidates and
retained the best completed candidate. This is a prospective abstention result,
not a successful ranking result.

A separate post hoc carry-forward baseline copied the aggregate change from one
Mochi run to the next. It predicted 11 looping cases and 67 correct answers,
compared with 11 and 66 observed. It used no Anarres starting-checkpoint
measurements and missed a four-answer math regression, so it is not the lead
evidence for this proposal.

## Candidate RL task mixtures

This proposal uses Marin's existing 100-mixture Mochi RL campaign. Seven
completed mixtures form the development set. The following four unopened
mixtures are the first prospective candidates under the published
metadata-only selection rule:

| Candidate | Equal-weight source families |
| --- | --- |
| `v3-mix-005` | NL-to-Bash, CalibForge, AIME, HardMath |
| `v2-mix-004` | Python methods-to-tests, CalibForge, AIME, HardMath |
| `v2-mix-006` | DAPO Math, SWE-Gym, end-to-end Git, AIME |
| `v2-mix-008` | DAPO Math, Polaris, NL-to-Bash, TACO |

Each mixture assigns 25% of its sampling probability to each listed source.
The exact source revisions, eligible tasks, sampler, rollout runtime, verifier,
optimizer, stopping rules, generated-token budget, checkpoint rule, seeds, and
evaluation procedure must remain fixed.

This panel is provisional until every source passes current qualification. The
top-ranked candidate contains a source with a documented verifier defect. If
that defect is unresolved, the frozen selection rule replaces the candidate
with the next qualified mixture rather than weakening the gate.

## Prospective test

The experiment has five stages:

1. Run a 64-attempt canary on the Mochi V5 SFT step-2100 starting checkpoint to
   verify model identity, task identity, token accounting, verifier results,
   failure handling, and retained trajectories.
2. Measure 26 source pools and seven completed RL mixtures without optimizer
   updates. Use complete-mixture holdouts to test whether the measurements add
   predictive value beyond the campaign mean and source-overlap baselines.
3. Measure the four proposed mixtures directly with 64 prompt groups and eight
   attempts per group, or 2,048 attempts total. Freeze the candidate ordering,
   expected target changes, regression risks, looping risks, uncertainty, and
   any decision to abstain.
4. Train the candidates under matched compute. The minimum comparison is the
   unchanged Exp5 allocation against the Anarres-selected mixture. Running all
   four gives the stronger ordering and regret test.
5. Score target-level error, pairwise ordering, regression detection, interval
   coverage, allocation regret including the option not to train, and total
   measurement, training, and evaluation cost.

Anarres will abstain if the prediction rule does not beat the declared
baselines under complete-mixture holdouts, if source measurements fail to
reconstruct direct mixture measurements, or if a candidate lies outside the
measured support.

## Initial compute scope

Anarres cannot currently serve or train the 535B Mochi checkpoint. Marin would
therefore run the checkpoint-dependent stages on its infrastructure. Anarres
would provide the frozen manifests, measurement and aggregation code,
prediction receipt, and scorer.

The proposed workload is:

| Stage | Initial scope |
| --- | ---: |
| Canary | 64 generation-only attempts |
| Development measurements | 6,912 generation-only attempts across 26 sources and seven completed mixtures |
| Prospective measurements | 2,048 generation-only attempts across four candidate mixtures |
| Minimum training comparison | Two matched 50-update Mochi RL runs |
| Stronger training comparison | Four matched 50-update Mochi RL runs |

The canary should measure attempts per accelerator-hour before the remaining
probe budget is reserved. Training and evaluation accelerator-hours should use
Marin's current Mochi campaign throughput rather than a linear extrapolation
from a different training procedure.

## What Anarres adds

Marin's existing method predicts pretraining-mixture outcomes from mixture
content. This experiment tests four additions for RL environment selection:

- measurements of how the starting Mochi checkpoint responds to each source
  and candidate mixture
- separate forecasts for task success, looping, and capabilities that must not
  regress
- validation that leaves complete mixtures out of model fitting, with an
  explicit option to abstain
- a prediction frozen before training and scored by regret, regression error,
  uncertainty, and total compute.

This design tests whether those additions improve a real Mochi mixture
decision. It does not assume that the pretraining result transfers to RL.

## What is needed from Marin

The next coordination step is to confirm:

- whether the four proposed allocations represent a useful Mochi decision
- the loadable V5 SFT step-2100 checkpoint and common generation-only runtime
- the fixed 50-update training contract, seeds, target metrics, regression
  margins, and current compute estimate
- access to run the starting-checkpoint measurements and at least the two-run
  matched comparison on Marin's infrastructure.

## Current status

The development archive, abstention decision, candidate-selection rule,
starting-policy probe plan, and prospective scorer are public. The experiment
is not ready to run until Marin reviews the panel and the checkpoint, source,
runtime, budget, seed, and target contracts pass their stated gates.

The separate loop-filtering and wait-demonstration SFT panel remains a possible
follow-up study.

## Technical record

- [Prospective protocol](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/PROSPECTIVE_PROTOCOL.md)
- [Development evidence](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Campaign candidates](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_RL_CAMPAIGN_CANDIDATES.json)
- [Starting-policy probe plan](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_STARTING_POLICY_PROBE_PLAN.json)
- [Prospective abstention](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE_V3.json)

This proposal is based on Marin's public work and is intended as a starting
point for technical coordination.
