# Predicting Mochi environment outcomes before training

Anarres proposes a prospective experiment with the Marin team running Mochi
post-training. The experiment asks whether measurements from one fixed Mochi
checkpoint can predict which of four supervised fine-tuning mixtures will
reduce repeated agent behavior while preserving task success at fixed compute.

Marin already provides the model, data pipeline, training system, and evaluation
suite. Anarres adds a decision test around that system. It qualifies the four
candidate mixtures, specifies the measurements, publishes predictions before
training, and scores whether those predictions identify gains and regressions.

The experiment tests one decision:

> Which candidate mixture should be used for the next bounded Mochi run?

## Evidence supporting the experiment

The strongest current result comes from Marin's public Grug pretraining-mixture
study. Marin introduced the content-based prediction method in
[issue 7067](https://github.com/marin-community/marin/issues/7067). Anarres
extended its evaluation by keeping repeated runs of the same mixture together,
holding out complete mixture-construction families, and measuring both
selection error and target-level harm. Across held-out construction families,
its mean pairwise ordering accuracy was 66.7%, compared with 50.0% for the
training-fold mean. Its normalized allocation regret was 0.154, compared with
0.297 for that baseline. These are pretraining-mixture results, not evidence
that the same method will predict Mochi post-training.

The second result tests when not to make a prediction. Before outcomes opened
for 93 candidates in Marin's Mochi RL data campaign, Anarres evaluated a public
source-overlap baseline. It achieved 47.6% pairwise ordering under complete-
candidate holdouts and failed its 50% advancement requirement. The frozen
decision therefore abstained from ranking the unopened candidates and retained
the best completed candidate. This is a prospective abstention result, not a
successful ranking result.

A separate post hoc carry-forward baseline copied the aggregate change from one
Mochi run to the next. It predicted 11 looping cases and 67 correct answers,
compared with 11 and 66 observed. It used no Anarres starting-checkpoint
measurements and missed a four-answer math regression, so it is not the lead
evidence for this proposal.

## Candidate mixtures

The proposed comparison uses
[Mochi SFT step 400407](https://huggingface.co/open-athena/Marin-Mochi-535B-A23B/tree/sft-fullab-v2-step-400407)
as the common starting checkpoint and changes only the training mixture:

| Candidate mixture | Change from the current mixture |
| --- | --- |
| Current | None |
| Loop-filtered | Remove traces that meet the frozen repeated-action rule, then replace their training tokens from the eligible base mixture |
| Wait demonstrations | Replace the same number of training tokens with verified demonstrations of waiting or polling |
| Loop-filtered with wait demonstrations | Apply both data changes |

This proposal uses only this four-mixture SFT panel. The separate 100-mixture
Mochi RL campaign is evidence for the abstention rule, not part of the requested
experiment.

Before measurement, every candidate must have fixed source memberships,
weights, and training-token counts. The four runs must share the starting
checkpoint, optimizer, learning-rate schedule, packing, loss mask, checkpoint
selection rule, seeds, and evaluation procedure. The filter must distinguish
repeated no-op behavior from genuine polling, and every wait demonstration must
show real elapsed waiting or a changing observation.

## Prospective test

The experiment has five stages:

1. Materialize and audit all four candidate mixtures.
2. For each candidate, sample 64 tasks and run eight independent
   starting-checkpoint attempts per task. Measure loss, repeated actions, wait
   behavior, task coverage, and cost. No optimizer update occurs in this stage.
3. Publish the candidate ordering, expected target changes, regression risks,
   uncertainty, and any decision to abstain.
4. Train the candidates under matched compute. The minimum comparison is the
   current mixture against the Anarres-selected mixture. Running all four gives
   the stronger test.
5. Score pairwise ordering, target-level error, regression detection, and
   allocation regret, which is the performance lost by selecting the predicted
   candidate instead of the best observed candidate.

Anarres will abstain if its prediction rule does not beat the declared
baselines under complete-candidate holdouts or if a candidate lies outside the
measured support.

## Initial compute estimate

Anarres cannot currently serve or train the 535B Mochi checkpoint. Marin would
therefore run every checkpoint-dependent stage on its infrastructure. Anarres
would provide the fixed manifests, measurement specification, prediction
receipt, and scoring code.

The initial budget below is an estimate from Marin's released runs, not a
resource reservation:

| Stage | Proposed budget | Public basis |
| --- | ---: | --- |
| Starting-checkpoint measurements | At most 1,775 GB200-hours | Run a 64-attempt canary, then 512 attempts per candidate: 64 tasks with eight attempts each, or 2,048 attempts total. This conservative ceiling scales from [Marin's sealed 823-trial Mochi panel](https://github.com/marin-community/marin/issues/12264#issuecomment-7190461858), which used 128 GB200s for about 5.4 hours. The canary will provide the launch estimate; existing traces can be reused only when the task and runtime match. |
| Minimum matched training pair | About 531 GB200-hours | Two 60-update runs on the one-rack, 64-GB200 Mochi SFT preset. [Marin reports 13.27 GB200-hours for three updates](https://github.com/marin-community/marin/blob/main/docs/tutorials/run-snowball-sft-on-h100.md), giving about 265 GB200-hours per candidate by linear extrapolation. |
| Matched post-training evaluation | At most 1,380 GB200-hours | Two evaluations capped at the cost of the sealed 823-trial panel. A canary should replace this ceiling with a measured estimate before launch. |

The initial upper bound is therefore about 3,700 GB200-hours, excluding failed
infrastructure attempts and optional checkpoint exports. The proposed
60-update comparison is a bounded pilot. It does not establish that the result
will hold over Marin's
[full production continuation](https://github.com/marin-community/marin/blob/main/docs/tutorials/run-snowball-sft-on-h100.md),
which used 704 GB200s for 58 hours per run and is not requested here.

## What Anarres adds

Marin's existing method predicts pretraining-mixture outcomes from mixture
content. This experiment tests four additions that matter for post-training:

- measurements of how the starting Mochi checkpoint responds to each candidate
- separate predictions for task success, looping, and capabilities that must not
  regress
- validation that excludes each candidate entirely from model fitting, with an
  explicit option to abstain
- a prediction frozen before training and scored by regret, regression error,
  and total compute.

This design tests whether those additions improve a real mixture decision. It
does not assume that the pretraining result transfers to Mochi.

## What is needed from Marin

The next coordination step is to confirm:

- whether these four mixtures represent a useful Mochi decision
- the exact source memberships and replacement rules for each mixture
- the starting checkpoint, 60-update pilot budget, and evaluation targets
- access to run the starting-checkpoint measurements and at least the two-arm
  matched comparison on Marin's infrastructure.

## Current status

The four-way panel is proposed but not ready to run. The current mixture and
starting-checkpoint loop evaluation are public. The filtered and wait-demonstration
mixtures still need fixed memberships and qualification before Anarres can
publish a candidate prediction.

## Technical record

- [Prospective protocol](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/PROSPECTIVE_PROTOCOL.md)
- [Development evidence](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Candidate panel](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/NEXT_MOCHI_SFT_PANEL_PROPOSAL.json)
- [Prospective abstention](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_RL_CAMPAIGN_PROSPECTIVE_FREEZE_V3.json)
- [Candidate readiness](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_LOOP_CANDIDATE_READINESS.json)

This proposal is based on Marin's public work and is intended as a starting
point for technical coordination.
