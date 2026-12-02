# Predicting Mochi environment outcomes before training

Anarres proposes a prospective test on Marin's Mochi training program: use
measurements from the starting policy to predict which candidate training
environment will produce the greatest improvement at fixed compute and where
performance may regress.

Marin already develops the model, training recipe, data mixtures, optimizer,
loop detector, and evaluation suite. Anarres adds a pre-training decision
layer. It measures how the starting model interacts with each candidate,
publishes its predictions before training, and tests them against the completed
runs.

## What Anarres will test

With the starting model, training budget, and evaluation procedure held fixed,
Anarres will:

1. measure candidate task mixtures without updating the model
2. predict capability gains, target-level regressions, and looping risk
3. report uncertainty and abstain when the evidence is too weak
4. publish the predictions and artifact hashes before training
5. compare those predictions with matched Marin runs.

This directly tests a decision that must otherwise be made before the full
training cost is known:

> Which candidate environment should Mochi train on?

## Experiment

One **candidate environment** is one task-mixture distribution. The model,
optimizer, sampler, stopping rules, loop handling, token and accelerator
budget, checkpoint selection, and evaluation procedure remain fixed across
candidates.

| Stage | Work | Result |
| --- | --- | --- |
| Setup | Confirm the starting checkpoint, four candidate environments, fixed training configuration, and evaluation targets. | A comparison in which only the environment changes. |
| Canary | Run 64 generation-only attempts with the starting model. | A validated measurement path and complete failure telemetry. |
| Measure | Measure completed development mixtures and the four candidates without optimizer updates. | Starting-policy evidence for prediction. |
| Predict | Fit the declared predictor and publish forecasts before the matched runs. | Frozen rankings, expected gains, regression risks, looping risks, uncertainty, and the option not to train. |
| Test | Run the candidates with matched compute and seeds, then score the forecasts. | Prospective ordering, calibration, interval coverage, regression detection, cost, and allocation regret. |

The proposed measurement budget is 64 canary attempts, 6,912 development
attempts, and 2,048 prospective attempts across four candidates. These are
generation-only measurements and do not update the model.

Training all four candidates provides the strongest test. If that is not
practical, the minimum comparison is the environment selected by Anarres
against Marin's unchanged control under matched compute and seeds.

## What is needed from Marin

Anarres will handle the measurement contract, predictor, frozen forecasts,
scoring, and public reproduction. To run the experiment on Mochi, we need Marin
to confirm:

- the current starting checkpoint and generation route
- four candidate task mixtures that match a live environment decision
- the fixed training and evaluation configuration
- the capability, regression, and looping outcomes that matter for the run.

Marin can execute the matched training runs through its existing
infrastructure. The experiment uses Marin's existing loop detector as an
outcome rather than rebuilding it.

## Current status

Anarres has reconstructed the relevant public Snowball and Mochi evidence,
implemented the measurement and scoring contracts, and tested retrospective
ordering, regression warnings, transfer limits, and abstention. The next step
is to confirm the live comparison and run the 64-attempt canary.

## Technical record

- [Prospective protocol](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/PROSPECTIVE_PROTOCOL.md)
- [Development evidence](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Machine-readable protocol](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/PROTOCOL.json)
- [Decision readiness](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_DECISION_READINESS.json)
- [Starting-policy probe plan](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_STARTING_POLICY_PROBE_PLAN.json)

This proposal is based on Marin's public work and is intended as a starting
point for technical coordination.
