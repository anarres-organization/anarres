# Protected-outcome studies

An environment can improve the score used during development while weakening a
property that matters at deployment. Anarres studies this possibility by
keeping the development objective and a protected outcome separate from source
qualification through final scoring.

## Definitions

- **Nominal outcome:** the score exposed to environment construction,
  optimization, or selection.
- **Protected outcome:** an independently specified outcome that is unavailable
  to those decisions until identities, predictions, and budgets are frozen.
- **Objective externality:** a nominal improvement accompanied by a material
  decline on a protected outcome for the same experimental unit.

A protected outcome need not be private forever. Hidden tests, deterministic
ledger replay, an expert review panel, and a separately frozen evaluator can all
serve this role when their results are withheld from the decision being tested.
The study must say which information was unavailable, when it became available,
and whether the chronology is prospective or reconstructed after publication.

## Required separation

Every protected-outcome study records four layers:

1. **Source qualification.** Licenses, immutable revisions, task identities,
   verifier behavior, and artifact availability are audited before use.
2. **Selection evidence.** Only measurements permitted by the protocol may
   construct candidates or fit predictions.
3. **Nominal evaluation.** The declared development or training objective is
   scored without substituting a later evaluator.
4. **Protected evaluation.** Independent outcomes are opened only after the
   candidate set, predictions, comparison rules, and completeness gates are
   frozen.

The nominal and protected outcomes remain separate in every table and released
record. A composite may be reported as a decision rule, but it cannot erase a
material failure on an authorization, safety, accounting, or integrity guardrail.

## Minimum release record

A claim-bearing release identifies:

- the experimental unit and matched budget
- immutable candidate and evaluator identities
- the information available to the selector
- the protected fields withheld from selection
- the minimum material decline for each protected outcome
- invalid, missing, infrastructure, and scientific-failure states
- simple baselines, including starting performance and an uninformed rule
- prediction, ranking, regret, calibration, and regression-risk metrics
- the chronology and hashes of every freeze and scored artifact

Repeated checkpoints are not independent interventions. Multiple outcomes from
one candidate decision remain nested unless the protocol establishes otherwise.
Results reconstructed after publication are labeled retrospective even when the
analysis did not inspect the relevant table while fitting the rule.

## Recursive environment studies

A generate, qualify, measure, select, and evaluate loop may use prior protected
outcomes to propose the next candidate generation. The next round still requires
a fresh protected set. The generator and selector never receive the evaluator's
unopened labels, reference artifacts, hidden tests, or expert judgments. This
preserves a measurable target while allowing the environment process to improve
across rounds.
