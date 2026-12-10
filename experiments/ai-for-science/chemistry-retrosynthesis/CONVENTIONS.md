# Chemistry retrosynthesis pool coordinates v1

- Stability: development
- Revision: `v1-development`
- Scope: fixed 2,000-task candidate training pools constructed from `LiteFold/RetroEnv-Curated` `train` (`13,200` tasks)

This convention defines outcome-blind pre-training coordinates for comparing
candidate retrosynthesis training environments before post-training. All
measurements come from training-partition task metadata, target molecules, and
reference routes (`tasks-private/train.jsonl`) without running policy rollouts
or opening `validation`, `test`, or the sealed `heldout` split.

## `difficulty_tier_entropy`

Shannon entropy in natural log units (`nats`) over the `easy`, `medium`, and
`hard` task difficulty tiers in the candidate pool. Unit: `nats`. Role:
`coverage`. Sample unit: candidate task pool. Direction: contextual.

## `mean_shortest_route_depth`

Arithmetic mean of the shortest known synthesis route length in reaction steps
across candidate tasks. Unit: `reaction_steps`. Role: `cost`. Sample unit:
candidate task. Direction: contextual.

## `constraint_variant_fraction`

Fraction of candidate tasks carrying a non-standard constraint variant
(`max_depth`, `restricted_stock`, `forbidden_class`, or `diversity`). Unit:
`fraction`. Role: `coverage`. Sample unit: candidate task pool. Direction:
contextual.

## `unique_first_reaction_class_count`

Count of distinct primary disconnection reaction classes represented across the
candidate pool. Unit: `reaction_classes`. Role: `coverage`. Sample unit:
candidate task pool. Direction: contextual.

## `first_reaction_class_entropy`

Shannon entropy in `nats` over primary disconnection reaction classes in the
candidate pool, measuring class balance beyond raw class presence. Unit: `nats`.
Role: `coverage`. Sample unit: candidate task pool. Direction: contextual.

## `unique_target_scaffold_fraction`

Distinct target Bemis-Murcko scaffolds (computed via RDKit, with acyclic sentinel
`ACYCLIC`) divided by candidate pool size. Unit: `fraction`. Role: `coverage`.
Sample unit: candidate task pool. Direction: contextual.

## `mean_target_heavy_atoms`

Arithmetic mean heavy-atom count across target SMILES strings in the candidate
pool. Unit: `heavy_atoms`. Role: `cost`. Sample unit: candidate task.
Direction: contextual.

## `mean_depth_budget`

Arithmetic mean episode `max_depth` reaction-step budget across candidate tasks.
Unit: `max_depth_steps`. Role: `cost`. Sample unit: candidate task. Direction:
contextual.
