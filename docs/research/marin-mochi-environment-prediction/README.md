# Predicting Mochi environment outcomes before training

Anarres proposes a prospective experiment with the team running Mochi
post-training: use measurements from the starting model to predict which task
mixture will produce the greatest improvement at fixed compute and where
performance may regress.

The Mochi team already develops the model, training recipe, task mixtures,
loop detector, and evaluation suite. Anarres adds a test of whether the outcome
of a training choice can be predicted before the full run. It measures how the
starting model interacts with each candidate mixture, publishes its predictions
before training, and compares them with the completed runs.

This directly tests a decision that must otherwise be made before the full
training cost is known:

> Which task mixture should be used for the next Mochi run?

## How the experiment works

Suppose the Mochi post-training team is choosing among four task mixtures for
the same training run. Anarres would:

1. run the starting checkpoint on a sample of tasks from each mixture, without
   updating the model
2. measure the learning signal, task coverage, failure modes, looping, and cost
   provided by each mixture
3. use those measurements and completed public experiments to predict the
   capability gains and regressions from training on each mixture
4. publish the ranking, expected changes, uncertainty, and the option not to
   train before the new training results are available
5. compare the predictions with training runs that use the same recipe,
   compute budget, seeds, and evaluations, changing only the task mixture.

Running all four mixtures provides the strongest test. If that is not
practical, the minimum useful comparison is the mixture selected by Anarres
against the team's unchanged control.

The exact sampling and scoring plan is recorded in the linked technical
protocol rather than repeated here.

## What is needed from the Mochi post-training team

Anarres will run the measurements, produce and publish the predictions, and
score the results. We need the team running the Mochi experiments to confirm:

- the starting checkpoint and four task mixtures under consideration
- the training setup that will remain fixed across mixtures
- the capability, regression, and looping evaluations that matter for the run
- the matched training results once those runs complete.

The experiment uses the team's existing training and evaluation infrastructure,
including its loop detector, rather than building a parallel pipeline.

## Current status

Anarres has reconstructed the relevant public Snowball and Mochi evidence,
implemented the measurement and scoring contracts, and tested retrospective
ordering, regression warnings, transfer limits, and abstention. The next step
is to confirm the live task mixtures and begin the starting-model measurements.

## Evidence so far

In a retrospective replay, results from one matching Mochi run implied 11
looping cases and 67 correct answers for the following 128-task evaluation. The
observed result was 11 looping cases and 66 correct answers. The replay was
constructed after both runs were public, so it is development evidence rather
than prospective validation. The experiment tests the approach prospectively
by publishing predictions before training.

## Technical record

- [Prospective protocol](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/PROSPECTIVE_PROTOCOL.md)
- [Development evidence](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Machine-readable protocol](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/PROTOCOL.json)
- [Decision readiness](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_DECISION_READINESS.json)
- [Starting-policy probe plan](https://github.com/anarres-organization/anarres/blob/main/experiments/surrogate-models/prospective-marin-rl-mixture-v1/MOCHI_STARTING_POLICY_PROBE_PLAN.json)

This proposal is based on Marin's public work and is intended as a starting
point for technical coordination.
