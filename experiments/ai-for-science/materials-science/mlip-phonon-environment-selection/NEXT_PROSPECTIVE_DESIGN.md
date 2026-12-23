# Next prospective materials decision

The first untouched test identified two boundaries that the next experiment
must address. Its predicted winner lay outside development support, and every
fine-tuned candidate underperformed the starting model. The next decision will
therefore include abstention and no training from the start.

This document is a design draft. It does not authorize training and does not
claim that a new candidate or target panel has been frozen.

## Decision

Given a starting interatomic potential and a fixed training-atom budget, choose
one supported data environment or retain the starting model. The decision is
scored on downstream physical utility, regression risk across individual
materials, and the full cost of measuring and training each candidate.

## Candidate construction

Construct a crossed panel with two physical source regimes and two signal
levels within each regime. Source regime and signal density must vary
independently enough to estimate both effects.

- one molecular-dynamics family at low and high signal density
- one rattled-structure family at low and high signal density
- equal processed atoms under one frozen fine-tuning contract
- matched effective coverage and target affinity where feasible
- every predictor coordinate inside the development support recorded in
  `POST_PROSPECTIVE_AUDIT.json`
- disjoint structures across all candidate environments

Candidate construction fails if these conditions cannot be met without using
target outcomes. A failed construction gate produces no training run.

## Target panel

Freeze a new material-identity panel from the unused Alexandria reservoir
before any new checkpoint is evaluated. The split must exclude all development,
first-prospective, qualification, and calibration materials. Composition,
space-group, atom-count, and starting-model stability summaries may be used to
balance the panel. Fine-tuned checkpoint outcomes may not enter membership.

The primary target remains mean phonon-frequency error under the released
physical workflow. Dynamical stability, workflow validity, and material-level
regressions remain guardrails. Candidate-local energy-force-stress validation
and reference-free physical certificates are mechanism measurements.

## Prespecified decision rule

1. Measure every candidate under the starting checkpoint.
2. Reject candidates outside development support or with failed verifier and
   reliability gates.
3. Predict utility and regression risk for each remaining candidate.
4. Charge measurement cost before comparing expected returns.
5. Select a candidate only when its lower utility bound exceeds zero and its
   predicted advantage over the next option exceeds the training-variation
   threshold.
6. Otherwise retain the starting model.

No-training is a decision arm with zero incremental utility and zero training
cost. Abstention is therefore scored directly rather than discussed after the
result.

## Evaluation

Report the complete utility curves and seed-level material outcomes. The
primary decision score is regret against the best candidate or no-training arm
at each budget. Secondary scores are curve RMSE, pairwise ordering, interval
coverage, target-regression ROC AUC and calibration, and the fraction of
proxy-improving checkpoints with negative physical utility.

Simple rules remain required baselines:

- no training
- target affinity
- signal density
- effective coverage
- fixed source family chosen on development data
- equal-weight signal, coverage, and affinity

The learned rule must change or improve a real decision relative to these
baselines. Accurate curve prediction without a decision advantage remains a
separate result.

## Freeze sequence

The candidate-construction code, target identities, coordinate support,
measurement costs, decision rule, uncertainty threshold, and evaluation
contract are hashed before training. Forecasts and baseline decisions are
serialized before any new target outcome is opened. A scored miss remains part
of the release.
