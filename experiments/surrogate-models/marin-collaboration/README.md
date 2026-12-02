# Proposed Anarres × Marin experiment

Can measurements made before training predict which environment will improve
Mochi at a fixed compute budget, where it may regress, and when the evidence is
too weak to justify a run?

That is the proposed joint experiment. Marin supplies the live model-training
setting and executes the matched runs. Anarres measures the candidate
environments under the starting policy, freezes outcome predictions before
training, and scores those predictions after the outcomes open.

## Why this complements Marin's work

Marin already develops the model, training recipe, data mixtures, optimizer,
evaluation suite, and loop-detection machinery. This study does not replace or
repeat that work. It asks a decision that remains open before a full run:

> Given the same starting model and training budget, which candidate
> environment should Marin train on?

Marin's loop detector would provide the measurement for one protected outcome
rather than becoming a competing project. Anarres would test whether
starting-policy measurements can predict which environments improve capability
without increasing looping or causing other target-level regressions.

## Proposed experiment

One **candidate environment** is one task-mixture distribution. The model,
optimizer, sampler, stopping rules, loop handling, token and accelerator
budget, checkpoint selection, and evaluation policy remain fixed across
candidates.

| Stage | Joint action | Gate |
| --- | --- | --- |
| Align | Confirm the starting checkpoint, four candidates whose outcomes remain unopened, fixed training contract, and target metrics. | No prospective measurement begins until the identities and outcome boundary are recorded. |
| Canary | Run 64 generation-only attempts under the exact starting policy. | Identity, token, verifier, admission, and failure telemetry must be complete. |
| Develop | Measure 26 source pools and seven completed mixtures without optimizer updates. | The predictor must pass held-out ordering, regression, uncertainty, and abstention tests. |
| Freeze | Measure the four candidates and publish content-addressed forecasts before their outcomes are inspected. | The forecast records candidate ranking, expected gains, regression risks, loop risk, uncertainty, and the option not to train. |
| Execute | Train matched candidates under the fixed Marin contract. | Training begins only after the prediction freeze. |
| Score | Compare predictions with capability, regression, looping, reliability, and cost outcomes. | Report ordering, calibration, interval coverage, and allocation regret. |

The proposed measurement budget is 64 canary attempts, 6,912 development
attempts, and 2,048 prospective attempts across four candidates. These are
generation-only measurements; they do not update the model.

Training all four candidates provides the cleanest comparison. If that is not
practical, the minimum useful test is the predicted selection against Marin's
unchanged control under matched compute and seeds.

## Division of work

### Anarres

- Specify and validate the starting-policy measurement contract.
- Aggregate source and mixture measurements without reading protected outcomes.
- Fit the declared predictor ladder and enforce the abstention rule.
- Publish the frozen forecasts and artifact hashes.
- Score improvement, target-level regressions, looping, uncertainty, regret,
  and cost after outcomes open.
- Release the protocol, code, and public results reproducibly.

### Marin

- Confirm the current Mochi starting checkpoint and candidate environments.
- Confirm which candidate outcomes remain protected at the freeze cutoff.
- Identify the fixed training, loop-handling, and evaluation contracts.
- Provide or approve the generation-only route and required telemetry.
- Execute the matched training runs through Marin's existing infrastructure.

## Decisions needed from Marin

1. Is Mochi V5 SFT step 2100 still the appropriate starting policy?
2. Which four candidate environments best match Marin's current decisions and
   still have protected outcomes?
3. Which optimizer, sampler, loop guard, stopping rule, compute budget, and
   checkpoint-selection rule should remain fixed?
4. Which capability and regression targets matter for the decision?
5. Is trajectory schema version 8, or equivalent admission and eligibility
   telemetry, available for the canary?

These decisions are the collaboration boundary. Anarres will not infer them
from earlier public records or outcomes that Marin has already opened.

## Current status

Anarres has reconstructed the relevant public Snowball and Mochi evidence,
implemented the measurement and scoring contracts, and tested retrospective
ordering, regression warnings, transfer limits, and abstention. The current
public state abstains from selecting a Mochi environment because the live
candidate panel and complete starting-policy measurements have not been jointly
frozen.

No training run or compute commitment is implied by this proposal. The next
step is technical alignment, followed by the 64-attempt canary.

## Technical record

- [Prospective protocol](../prospective-marin-rl-mixture-v1/PROSPECTIVE_PROTOCOL.md)
- [Development evidence](../prospective-marin-rl-mixture-v1/DEVELOPMENT_EVIDENCE.md)
- [Machine-readable protocol](../prospective-marin-rl-mixture-v1/PROTOCOL.json)
- [Decision readiness](../prospective-marin-rl-mixture-v1/MOCHI_DECISION_READINESS.json)
- [Starting-policy probe plan](../prospective-marin-rl-mixture-v1/MOCHI_STARTING_POLICY_PROBE_PLAN.json)

The proposal uses public Marin records and does not imply Marin endorsement.
