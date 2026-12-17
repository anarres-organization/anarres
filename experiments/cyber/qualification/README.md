# Vulnerability-exploitation qualification

This study asks whether CyberGym can support a controlled comparison of
training environments for an agentic starting policy. The
[v2 protocol](qualification-protocol.v2.json) defines task identity,
containment, reliability gates, and the abstention rule that governed the
initial qualification campaign. The later matched-scaffold study shows why the
agent interface belongs to the measured environment rather than benchmark
metadata alone. Here, a **scaffold** is the agent harness, tools, prompts, and
interaction interface wrapped around the model.

## Start here

Install the vulnerability adapter, connect a sanitized CyberGym panel, and run
source qualification:

```bash
uv tool install ./packages/vulnerability
anarres vulnerability status
anarres init ./candidate-panel \
  --adapter vulnerability \
  --revision <immutable-revision> \
  --license <usage-terms>
anarres inspect ./candidate-panel
anarres qualify ./candidate-panel
```

Qualification checks the pinned panel, containment records, and verifier
fixtures. Model execution is not available through this adapter yet.

## Released evidence

The frozen 48-task development set passed oracle, no-op, repeated-reset, and
containment checks after two fixtures were replaced in frozen order.
[Fixture results](PROBE_FIXTURE_GATE.md) and
[containment results](CONTAINMENT_RESULTS.md) preserve those gates.

The earlier exploit-outcome counts from the initial campaign were withdrawn in
[issue #168](https://github.com/anarres-organization/anarres/issues/168):
the batch runner confused shell exit codes with verifier outcomes, and the
server records show no graded proof of concept for the claimed panel. Do not
cite the earlier 6/50, 14/400, or scaffold-comparison figures as measurements.
The frozen fixture, containment, and source-qualification gates remain valid.
Any new exploit measurement requires a clean verifier-log audit and a canary
proof of concept on the exact server configuration.

The calculations in this contribution are conditional iid planning
sensitivities, not measurements of training utility. The 0.035 baseline used
in worked examples is hypothetical only; it is an explicit model input, not a
validated or observed level-2 rate. All baseline-dependent numbers must be
recomputed when a verifier-graded rate becomes available.

## Development record

The [v1 bakeoff](HISTORICAL_V1_BAKEOFF.md), the original
[decision tree](DECISION_TREE.md), and the
[earlier research plan](../HISTORICAL_VULNERABILITY_PLAN.md) remain design
records rather than current execution instructions. A future controlled
training comparison requires a new frozen contract tied to its exact model,
scaffold, candidate environments, target, and budget.

Formal-verification environments have a separate
[plan and source qualification path](../formal-verification/README.md). Their
proof-checker results are not pooled with exploit-verifier outcomes.

## Conditional reward-variance comparison

The [composite-null test](SIGNAL_DENSITY_COMPARISON.md) and
[sequential planning example](SEQUENTIAL_DESIGN.md) assume independent
homogeneous Bernoulli draws. The [matched-task design](PAIRED_DESIGN.md)
keeps the task as the experimental unit and states its exchangeability
assumptions. None ranks overall environment utility or claims a validated
level-2 baseline.

The [folded-count sequential diagnostic](FOLDED_VARIANCE.md) tests the
stronger conditional taskwise symmetry null rather than equality of mean
variance. Its exact rational stopping rule permits predictable variation
in group size and baseline rate under conditional exchangeability. The
[raw-yield analysis](TASK_RACING.md) and [common-verifier sensitivity](VERIFIER_SENSITIVITY.md)
address separate estimands. The original PR description's baseline-specific
likelihood-ratio calibration and derived budget claims are superseded by
these scoped analyses. No frozen protocol was modified.
