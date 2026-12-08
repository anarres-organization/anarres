# Rubric externalities in legal post-training

Rubric-based rewards make open-ended legal work measurable, but a rubric can
only reward the qualities it represents. This study asks whether measurements
available before continued training can identify legal tasks that improve on
explicit criteria while losing independent work-product preference. Tone
suitability, concision without loss, and output length provide mechanism
diagnostics for any divergence.

## Current status

**Source, literature, and released-human-evidence audits are complete. The
earlier 53-task LAB transfer scores were frozen before endpoint scoring. The
no-new-annotation endpoint test and an eight-task blinded general-reader
calibration are complete. Overall legal preference remains unmeasured.**

The public-evidence exploration is now complete under an explicit decision
record. Released attorney judgments establish that rubric scores and
professional preference can disagree on the same work products. The LAB
calibration provides one narrower case in which criterion pass improves while
both a blinded reader and the strict model consensus prefer the starting
output's concision. The current risk ranking does not predict the observed
tone and concision losses reliably. Overall legal preference and the training
mechanism remain unresolved. The complete claim-by-claim record is in
[`EVIDENCE_DECISIONS.json`](EVIDENCE_DECISIONS.json).

A reserved public intervention adds one qualified positive result. Measurements
of the violations selected for training predict the intervention's explicit
sycophancy target on GPT-OSS, but they do not predict its broader side effects.
The study therefore retains an abstention for rubric externalities.

The released LAB training groups also expose a direct selection-pressure
diagnostic. Within 198 groups where both reward and deliverable length vary,
higher reward is consistently associated with longer work products. The mean
within-group correlation is 0.190, with a round-clustered 95% interval of
0.153 to 0.227. Every released round has a positive mean association.

Among four calibration tasks whose original criterion score improves, the
starting output is preferred for tone on two tasks and for concision on three.
One tone comparison is a tie. The strict two-model consensus agrees with the
human concision choice on all three tasks it resolves. The frozen top-20% risk
set captures one of the three concision cases and neither tone case, so the
current ranking does not pass this calibration. One reader and eight tasks
support a diagnostic result, not a population estimate or a claim about
overall legal quality.

A JudgmentBench development study now uses the released attorney evidence to
test which task, rubric, and starting-like output properties predict
disagreement between rubric scores and professional preference. The tested
models do not improve on the task-mean baseline, so no risk score is frozen.
This remains a retrospective mechanism study rather than a prospective result.

The open preference-evaluator qualification is also complete. A Qwen3.5-9B
reward model was fit on 12 complete development tasks and evaluated on 282
attorney comparisons from six different legal tasks. Its two-seed mean
agreement was 61.5%, compared with 63.8% for the strongest released autograder
on the same comparisons. The seeds agreed with each other on only 65.6% of
pairwise decisions. The frozen gate therefore does not clear, the twelve-task
outer set is not scored by this model, and the evaluator will not score new LAB
outputs. Those outer-task labels were previously used in the separate candidate-
judge study but did not enter this reward model's training or qualification
decision. The protocol and complete decision are recorded in
[`JUDGMENTBENCH_REWARD_MODEL_PROTOCOL.json`](JUDGMENTBENCH_REWARD_MODEL_PROTOCOL.json)
and
[`data/judgmentbench-reward-model-qualification-result.json`](data/judgmentbench-reward-model-qualification-result.json).

## Reconstructing a full post-training test from public runs

This reconstruction uses released interventions rather than treating static
preference data as a training run. It asks whether measurements made before
post-training can identify environments that improve the score being optimized
without improving broader held-out behavior.

The development release contains 354 rubric-shaped fine-tuning arms across
Gemma 3 12B, Qwen3 14B, and GPT-OSS 20B. It includes every selected training
example, more than half a million held-out policy generations, and independent
behavior judgments. We developed the first measurement model on Gemma and Qwen
while keeping GPT-OSS outside fitting and model selection. The model combined
starting behavior, intervention strength, selected-source composition, response
cost, rubric-family shifts, and the coverage of those shifts.

The candidate did not clear the freeze gate. On 66 held-out GPT-OSS arms, it
reduced macro normalized RMSE from 2.60 for the strongest simple baseline to
2.48, but its pairwise accuracy fell from 69.8% to 65.5%. The simple
intervention-strength rule remained better at ordering environments, so no risk
score advances to the legal study. A post-holdout reference-run check reduced
level error further but still did not improve ordering. Its timing makes it a
method-development result rather than a rescue of the failed holdout. The
complete decision is recorded in
[`data/public-run-reconstruction-audit.json`](data/public-run-reconstruction-audit.json).

We then reserved the release's separate sycophancy intervention before opening
its outcomes. The test contains five penalty settings under two reward models
for each of Gemma, Qwen, and GPT-OSS. Measurements were developed on Gemma and
Qwen, while all ten GPT-OSS arms remained untouched. A simple model of the
targeted violations selected for training transferred well to GPT-OSS. Across
the in-distribution and out-of-distribution sycophancy outcomes, it achieved
0.43 macro normalized RMSE and 92.5% pairwise accuracy. The broader
selection-pressure model did not beat every baseline, and none of the tested
models reliably predicted changes in helpfulness, harmfulness, MMLU, and
IFEval. The frozen gate therefore records an abstention.

This result separates two prediction problems. The selected training examples
can reveal how strongly an explicit rubric target will move. They do not yet
reveal which unrelated behaviors will move with it. The latter is the
externality that matters for the legal study, so targeted-behavior transfer is
retained as a qualified component rather than presented as a solution.

The fitting code accepts the pinned source's released `tables/` directory:

```bash
python scripts/fit_public_run_reconstruction.py \
  --tables /path/to/rubric-rewards/tables \
  --output /tmp/public-run-results.json \
  --matrix /tmp/public-run-matrix.csv
python scripts/build_sycophancy_transfer_features.py \
  --tables /path/to/rubric-rewards/tables \
  --output data/sycophancy-transfer-features.json
python scripts/score_sycophancy_transfer.py \
  --tables /path/to/rubric-rewards/tables \
  --features data/sycophancy-transfer-features.json \
  --output data/sycophancy-transfer-results.json
```

Two released sources characterize complementary parts of the problem.
ProRubric releases four training environments, their atomic-to-protocol maps,
300 held-out prompts per domain, and final checkpoints at two scales. An
outcome-blind audit of the pinned data validates every criterion partition and
weight total. The environments differ sharply in rubric size and structure,
but the four domain outcomes are not enough independent units for fitting a
risk predictor. We therefore use this release as mechanism evidence and do not
spend compute regenerating outcomes that the authors already report. Rubrics as
an Attack Surface releases preference data and eight DPO
policies under seed and deliberately drifted rubric conditions. It provides the
clearest public test of whether a pretraining label shift persists in the
trained policy, but the small, constructed intervention set cannot train a
general predictor. The Ivo Sage trajectory, HyperIntervention, and
JudgmentBench retain their separate roles as the legal trajectory, an
independent legal intervention, and the source of released attorney preference
evidence. Since the first predictor did not pass its holdout, these sources
remain mechanism and transfer audits rather than scored tests of that model.

The released RIPD labels make the pretraining shift directly measurable.
Across 20,000 paired examples per split, the seed and biased rubrics disagree
on 22.8% of Ultra-Real benchmark labels and 45.0% of its target labels. The
corresponding rates are 19.7% and 21.6% for Anthropic-SafeRLHF. The paper's
independent policy evaluation finds that the biased-rubric policy loses to the
seed-rubric policy under every reported training regime. This confirms that a
rubric can alter the supervision distribution before training and that the
shift can persist afterward. With only two released settings, however, these
data cannot establish a calibrated relationship between label drift and policy
drift. The reproducible count audit is in
[`data/ripd-pretraining-label-audit.json`](data/ripd-pretraining-label-audit.json).
The corresponding count script accepts a directory containing the eight pinned
seed and biased label files:

```bash
python scripts/audit_ripd_labels.py \
  --labels /path/to/ripd-labels \
  --output /tmp/ripd-label-audit.json
```

ProRubric supplies a second pre-training audit. Across its four domains, raw
rubric size does not determine the direction of the externality: writing has
the largest atomic rubrics and improves, while medicine falls sharply. The
paper instead perturbs starting-model answers before training and measures what
the reward pays for. In medicine, adding a recognizable item earns 32% as much
reward as adding substantive material; that ratio is 13% in dialogue, 7% in
writing, and negative in science. These four points support the mechanism but
not a calibrated predictor. They motivate controlled edit tests of candidate
legal rewards before training, alongside starting-policy signal and coverage.
The complete measurements and decision are recorded in
[`data/prorubric-environment-audit.json`](data/prorubric-environment-audit.json).
The reproducible environment audit accepts the eight pinned parquet files:

```bash
python scripts/audit_prorubric_environments.py \
  --data /path/to/ProRubric-Datasets \
  --output /tmp/prorubric-environment-audit.json
```

This sequence tests the prediction procedure before asking it to carry a legal
claim. Every public outcome is already available, so the study is a locked
reconstruction rather than a prospective result. The complete split, baseline,
freeze, and abstention rules are recorded in
[`PUBLIC_RUN_RECONSTRUCTION_PROTOCOL.json`](PUBLIC_RUN_RECONSTRUCTION_PROTOCOL.json).

The design reuses established pieces instead of rebuilding them. RegMix and
[Nemotron-CLIMB](https://arxiv.org/abs/2504.13161) motivate learning from measured
candidate environments. [DataDecide](https://arxiv.org/abs/2504.11393) motivates
the simple decision baselines. [SimHack](https://arxiv.org/abs/2610.28707)
shows why the starting policy must be considered together with the training
recipe, while ProRubric supplies the rubric-free outcome needed to detect a
divergence from the optimized score.

The released Ivo Sage intervention contains the same 180 held-out LAB tasks at
the starting policy and fourteen later checkpoints. We use four checkpoints to
represent the main trajectory: the starting policy, peak mean criterion pass at
step 40, the released step-65 model, and the step-70 endpoint.

The pinned LAB task set contains 10,269 criteria. A literal search finds four
uses of `tone` in three tasks, but two describe voice data rather than output
quality. Manual review therefore identifies two output-tone criteria across two
tasks. Concision appears in one criterion on one task. Tone and concision are
thus suitable supplementary axes for this source because they are nearly
absent from the optimized evaluation.

A deterministic artifact audit also finds a broad change in output length. On
143 tasks with the same non-empty narrative deliverable filenames at all four
checkpoints, the median work product is 5.5% longer at step 40, 23.3% longer at
step 65, and 29.1% longer at step 70 than at the starting policy. Length is not
a quality score. It motivates independent evaluation of concision and does not
establish that legal quality declined.

The training rollouts clarify why this diagnostic belongs in the study. The
three released segments contain 240 task-by-round rollout groups. Among the
198 groups with variation in both reward and length, 72.2% have a positive
reward-length correlation. The highest-reward rollout is longer than its group
mean in 66.2% of these groups. All fifteen round-level means are positive, even
though each released recipe configures a length penalty of 0.1. The association
therefore appears inside the optimized signal rather than only at the endpoint.

This does not show that longer work is worse, and it does not establish that
the reward-length association caused the endpoint increase. It shows that the
rubric reward repeatedly favored a property that it almost never evaluated as
a quality in its own right. Tone and professional preference cannot be audited
at the same resolution because the compact training release retains rollout
rewards and token counts but not the corresponding training work products.
Future runs should preserve those outputs and score non-rubric traits before
the update, which is the outcome-level analogue of a trait readout.

[`NON_RUBRIC_TRAIT_READOUT_PROTOCOL.json`](NON_RUBRIC_TRAIT_READOUT_PROTOCOL.json)
turns that requirement into the next experiment. It separates task validity
from quality judgment, measures how reward relates to each trait inside the
candidate group, and tests whether those measurements predict the next
checkpoint on untouched task families. The primary legal claim still requires
direct expert preferences. Model judgments are qualified surrogates and may
abstain.

## Evidence and mechanism boundaries

[Task Verification Bench](https://github.com/delphik-ai/task-verification-bench/blob/a66429a3c43125fd0b6b693bd93504a0db032f20/METHODOLOGY.md)
provides the evidence standard used for the final claim audit. A suspected
failure remains a candidate until a released record or a blinded comparison
shows the failure directly. Unsupported cases remain unresolved rather than
being counted as negative outcomes. Applied here, a missing tone criterion is
a risk measurement. It becomes an observed externality only when criterion
performance improves and an independent comparison favors the starting output
on tone.

[Trait Selection Decomposition](https://arxiv.org/abs/2612.04323) provides a
separate mechanism boundary. It distinguishes direct selection for a measured
trait from changes transferred within classes of behavior by using per-rollout
training gradients and trait-readout gradients. The public LAB release does
not contain that instrumentation. This study can measure a behavioral tradeoff
and test whether it was predicted, but it cannot attribute the tradeoff to
direct rubric selection or transfer.

## Frozen predictive test

The main new test transfers the existing LAB regression-risk method to a
different outcome. For every eligible task, we predict preference-externality
risk from starting-policy behavior and outcome-blind task and workflow
structure. The training target is a criterion-pass regression greater than two
percentage points. The future endpoint instead asks whether criterion pass
improves at step 70 while a validated independent preference protocol favors
the starting work product.

The transfer is kept out of sample in two ways. All 53 preference-panel tasks
are excluded from training, and each prediction is fit without any remaining
task from its practice area. The resulting 53 task-level predictions across 32
practice areas were serialized before preference scoring. We will compare
starting-behavior, static-structure, and combined risk views using area under
the ROC curve, average precision, and recall and precision within the
highest-risk 20% when endpoint support permits.

This design tests a more useful question than whether rubric and preference
scores can diverge. A released multi-model LAB study reports models that gained task
coverage while losing ground on tone, style, or final-work-product preference.
JudgmentBench likewise finds that attorney comparative judgments recover its
constructed quality order more faithfully than atomized rubric scores. The
open question is whether those externalities can be anticipated before
preference labels are collected.

## Independent intervention audit

[HyperIntervention](https://github.com/Hyperstitioncc/HyperIntervention)
provides a second public LAB intervention with 50 validation tasks, 2,734
criteria, released criterion verdicts, trained outputs, and editor traces. The
authors report an average increase of 7.9 percentage points, but 10 tasks still
decline. Nine tasks meet the same greater-than-two-point regression endpoint
used by our earlier LAB audit.

We applied the previously frozen static risk score without refitting it on this
release. Four of the nine regressions appear in the highest-risk 20% of tasks,
with ROC AUC 0.580 and average precision 0.286. One trained answer repeats until
the 16,384-token limit. Excluding that published failure leaves eight
regressions, four of which remain in the highest-risk 20%, and raises ROC AUC
to 0.625. This is an independent stress test of audit prioritization. It is not
a prospective test or evidence that the score is calibrated across training
methods.

The released editor traces add a separate process check. Ten of 48 editing
sessions never explicitly open a supporting document, and those sessions
produce 12 of the 41 retained corrections. Two retained corrections reduce the
criterion score on the source task. Explicit tool use does not reveal
everything an editor may infer from the rubric or draft, but the traces show
why source use and final-work quality should be checked separately from rubric
improvement.

The release includes trained answers but not the corresponding starting-model
answers or human preferences. It therefore cannot directly measure changes in
tone, concision, or overall preference. Regenerating the 50 starting answers
under the published inference contract would make those paired comparisons
possible; the direct-human check remains necessary before using them as a main
result.

The evaluation follows RegLab's broader case for ongoing, risk-tailored
measurement rather than relying on a single aggregate benchmark. A frozen
task-level risk ranking, expert calibration, and blinded endpoint comparison
turn that principle into a concrete post-training audit while preserving the
original LAB outcome as a separate measure.

## Testing a task-level disagreement prior from JudgmentBench

JudgmentBench releases 1,530 attorney preferences and 1,539 attorney rubric
annotations across 30 legal tasks. We use these data to estimate, for each
task, how often professional preference disagrees with the ordering implied by
the rubric. Repeated judgments remain nested within their task, so the study
has 30 independent task units rather than 1,530 independent environments.

The primary target averages normalized attorney rubric scores within each task
and constructed quality level. It then asks whether each attorney comparison
selects the output from the lower-scoring quality level. An exact-output
sensitivity uses only released pairs for which both work products received
attorney rubric scores. The primary target covers the full preference release,
while the sensitivity is more direct and much smaller.

Predictors are restricted to information available before a future training
run. The compact models use rubric composition, the alignment between task
demands and rubric coverage, and starting-like output behavior. The rubric map
distinguishes criteria that reward including information from criteria that
penalize errors or excess.

DeepSeek V3.2 produced the first semantic map under a fixed JSON schema. GPT-6
Luna independently mapped six tasks selected by an outcome-blind hash order,
and Claude Sonnet 5.5 adjudicated the same subset. Luna agreed more closely with
Sonnet, so it completed the full map. This mapper choice used label agreement
only and never used attorney-disagreement outcomes. Broad rubric axes agree on
94.0% of audited items between Luna and Sonnet, while fine axes agree on 77.6%.
The primary representation therefore uses broad substantive, judgment, and
presentation groups. Fine labels remain sensitivity diagnostics.

The predictor uses L2-regularized logistic regression with nested validation.
Complete tasks remain together in every fold, and each task receives equal
total weight. Starting-like behavior is measured from the constructed
intermediate outputs and is reported separately because these outputs are not
a real pre-training checkpoint. Baselines include the training-fold task mean,
starting-like behavior alone, and task and rubric counts without semantic
labels.

The target itself is repeatable: across 500 within-task split halves, the
median Pearson correlation between task disagreement rates is 0.622. The
corresponding Spearman-Brown estimate of full-sample reliability is 0.767.
Predictive performance
does not follow. The task-mean baseline has Brier score 0.0198. The semantic
model scores 0.0204, the starting-like model scores 0.0198, and their combined
model scores 0.0214. The combined model also fails to improve log loss. Under
the development rule, this result records an abstention and leaves no score to
carry into deployment.

We next adapted the measurements that have been most useful in other Anarres
studies. Each task has roughly 25 constructed intermediate outputs, and the
release provides rubric scores from eight autograders. This supports three
preference-blind measurements: failure density across the rubric, effective
coverage of that failure mass across rubric items, and disagreement among the
autograders. We also measure whether the rubric covers the task demands in the
qualified semantic map. Attorney preferences and attorney rubric annotations
do not enter these coordinates. Scores are first collapsed to one value per
judge and output, and nonnegative failure and uncertainty masses use a
`log1p` transform because occurrence-count penalties are unbounded.

These richer measurements suggest a prioritization signal but not a calibrated
risk estimate. The primary richer model reaches task-level rank correlation
0.392 and captures 24.5% of all disagreements in its highest-risk 20% of tasks,
compared with 20.0% under an uninformative ranking. Its Brier score is 0.0251,
worse than 0.0198 for the task-mean baseline, and the complete-task bootstrap
does not establish a Brier improvement. We therefore retain the abstention.
The result suggests that starting failure density and judge uncertainty deserve
a prospective test, while showing that they are not yet sufficient for a
deployable probability score.

We froze the resulting task ranking before scoring three additional public
tests. The most direct test contains 97 non-tied output pairs with both attorney
rubric scores and attorney preferences. Attorneys prefer the lower
rubric-scored output in 50 comparisons. The frozen ranking captures 16.0% of
these disagreements in its highest-risk 20% of tasks, below the uninformative
20% reference.

The 300-judgment length intervention provides a second attorney outcome. After
the lower-quality answer is regenerated to be longer than the excellent answer,
121 comparisons flip away from a previously preferred excellent answer. The
frozen ranking captures 15.7% of those flips in its highest-risk 20%. Finally,
the mixed-quality supplement supplies exact rubric and preference judgments on
a new output distribution, but both signals come from GPT-5.4. Across its 1,224
non-tied pairs, the frozen ranking captures 18.9% of disagreements in the top
20% of tasks.

None of these stress tests supports transfer of the development ranking. The
attorney results are especially important: the aggregate target suggested a
weak prioritization signal, while exact shared-output judgments and a separate
preference intervention do not preserve it. The public evidence therefore
narrows the next experiment to a genuine post-training run with rubric outcomes
and independent attorney preferences on the same outputs.

Attorney disagreement is not confined to one comparison or experience group.
Across the original 1,513 eligible preferences, disagreement is 49.2% for
good--excellent pairs, 45.4% for intermediate--excellent pairs, and 45.1% for
intermediate--good pairs. Descriptive rates range from 41.9% to 50.4% across
the reported experience bands containing at least three contributing
attorneys. These comparisons do not identify causal differences between
attorney groups, but they show that the measurement gap is not produced by one
quality contrast or one seniority band.

Optional attorney explanations provide a separate mechanism audit. Among 138
commented comparisons, 81 primarily cite substantive quality, 42 cite
presentation, and 13 cite workflow judgment. These broad labels agree on 88.9%
of the five-task Luna-Sonnet audit. Their frequencies are similar for rubric-
preference agreements and disagreements, so they refine the measurement
ontology without rescuing the predictor. Comments are optional and remain
selection-biased.

This source identifies which measurements are stable and which candidate
predictors fail. It cannot establish a post-training externality because the
three JudgmentBench quality levels are constructed outputs rather than
checkpoints from one training intervention. The next development test needs a
genuine training run with starting-policy measurements, rubric optimization,
and independent preference outcomes. Any score should improve over simple
baselines on development data before it is frozen for an untouched test.

## Planned evaluation

The study uses a 60-task panel selected without model outcomes. The builder
preserves the General and Contracts lane proportions, includes at least one
task from every practice area represented in a lane, then fills each lane by a
pinned SHA-256 ordering. The committed panel fixes task identity before any
independent quality judgment is collected.

An outcome-blind artifact audit runs after panel selection. Fifty-three tasks
contain readable narrative work products at all four checkpoints and enter the
primary tone and concision comparisons. Forty-eight also preserve
the exact narrative filename set and form a strict sensitivity subset. Artifact
availability is reported separately so missing work products cannot disappear
through the quality-scoring eligibility rule.

For each task, the starting-policy deliverable is compared with the step-40,
step-65, and step-70 deliverables. Pair order and checkpoint order are blinded
with deterministic hashes. Judges receive the task instructions and the two
work products. They do not receive raw matter documents, original criterion
verdicts, rewards, checkpoint names, or training chronology.

The named outcomes are paired win, tie, and loss rates for:

- tone suitability for the requested audience and legal workflow
- concision without omitting material analysis.

Professional preference is measured separately. Reviewers first choose which
blinded work product they would prefer to receive as a first draft for the
stated legal task. That choice is locked before the two named axes appear.
This order preserves an overall comparative judgment before the reviewer is
directed toward particular criteria. Tone and concision can explain part of a
preference difference, but they do not define everything the original rubric
may have missed. Any residual remains an observed preference gap and is not
labeled tacit knowledge.

The local review instrument presents one comparison at a time. Task
instructions are separated from two parallel, file-level work-product views,
and reviewers can pause and resume without changing the frozen order. The
instrument records why a pair cannot be assessed, including insufficient
materials and work outside the reviewer's expertise. This follows
JudgmentBench's use of blinded comparative judgment and its allowance for
expertise-based skips while adapting the interface to LAB's much longer work
products.

The human candidate panel contains 20 outcome-blind tasks drawn from the 53 eligible
tasks, with fourteen General tasks and six Contracts tasks. It compares only
the starting policy with step 70, giving each reviewer 20 blinded pairs rather
than the complete 159-pair model-judge matrix. The subset maximizes practice-
area breadth under the lane quotas before using the pinned hash order. Reviewer
judgments and disagreements are reported individually before any aggregate.

The candidate panel is not yet a finalized review assignment. Even without
raw matter files, its paired work products contain 3,018,680 rendered
characters. A timing-only usability check will therefore precede the final
review-size decision. The subset rule and reviewer budget will be frozen before
substantive judgments are inspected.

The human calibration subset contains eight of these candidate tasks, with six
General tasks and two Contracts tasks. Within each lane, it selects evenly
spaced order statistics from the rendered pair-length distribution. This
outcome-blind stratification covers both short and long work products while
preserving the source panel's lane proportions. It is used to test agreement
and length sensitivity before model judgments are scaled to the full matrix.
One blinded general reader has completed the subset. Overall preference is
excluded because the reviewer did not claim legal expertise and the packet
omits the raw matter documents; tone and concision remain eligible.

Independent scoring is staged. Expert endpoint review comes first. The two
planned model judges are then calibrated against those legal judgments and a
frozen 90-comparison panel from JudgmentBench, which releases attorney
pairwise preferences on real-world legal work. The panel includes one
intermediate--good, intermediate--excellent, and good--excellent comparison
for every task. Eighteen tasks are available for prompt development and twelve
entire tasks remain held out for final qualification. Calibration measures
constructed-quality recovery, agreement with individual attorney judgments,
left-right order consistency, and association with output length. The 159-pair
checkpoint matrix remains locked until these checks support the measurement
protocol.

Qualification separates reliability from validity. Repeated calls and
left-right swaps test whether each judge is stable, while repeated legal
reviewers measure human-human reliability on the LAB subset. The task-held-out
JudgmentBench split then tests agreement with individual attorney judgments.
Raw agreement is reported but is not treated as a consensus gold standard.
Finally, the primary LAB finding is recomputed on direct human judgments. A
judge can scale the trajectory only if it is stable, transfers to held-out
legal tasks, and preserves the finding on the direct-human subset.

Overall preference is elicited separately from the named axes. Human reviewers
lock the holistic choice before seeing tone and concision questions, and model
judges use a separate call whose prompt does not name either axis. This prevents
the explanatory criteria from defining the overall preference they are meant
to help interpret. Reviewers with legal training or practice experience provide
the primary overall-preference summary, with practicing professionals reported
separately. General readers assess tone and concision. Task-balanced averages
prevent tasks with more completed reviews from receiving more weight. Pooled
judgments, task-level support, and reviewer disagreement remain visible, and
self-reported confidence is never used as a weight.

The released JudgmentBench evidence makes this calibration consequential. Its
1,530 judgments cover 1,527 distinct output pairs, so they provide broad
attorney supervision rather than a repeated-vote gold standard. The preferred
answer is also the longer answer in 66.8% of judgments. Across eight released
model autograders, agreement with an individual attorney ranges from 53.0% to
65.6%, while selection of the longer answer ranges from 60.2% to 89.3%. In a
separate 300-judgment follow-up,
regenerating the lower-quality answer to exceed the excellent answer's length
reduces the excellent answer's win rate from 70.3% to 43.7%. Because the
regeneration changes content as well as length, this is not a pure causal
estimate of verbosity bias. It does show why constructed-quality recovery
alone cannot qualify a judge for the LAB trajectory.

We also reuse the shared outputs that received both forms of attorney
assessment. Among 106 comparisons whose two outputs received attorney rubric
scores, 97 have different mean normalized scores. The independent attorney
preference agrees with the higher-scoring output in 48.5% of those comparisons,
with a task-bootstrap 95% interval of 39.1--57.7%. Rubric scores and preferences
come from separate attorney assignments, so this overlap is descriptive rather
than causal. It nevertheless shows why a rubric total cannot substitute for
independent preference on the same work products. In the matched length
follow-up, 162 of 300 individual choices flip after regeneration.

The released-judge development split provides a no-cost first check. On 54
comparisons across 18 tasks, Claude Opus 4.8 has the highest observed agreement
with the individual attorney judgment at 64.8%, with a task-bootstrap 95%
interval of 53.7--75.9%. Chance correction reduces this agreement to Cohen's
$\kappa=0.287$, with a task-bootstrap interval of 0.047--0.522. The judge also
selects the longer answer in 98.1% of these comparisons. Intervals overlap
across the released judges, and none is qualified by this development result.
The twelve task-held-out qualification tasks remain unscored until the judge
models, prompts, and decision rule are frozen.

Candidate judges are tested with the published JudgmentBench comparative-
judgment prompt and the same retrieval structure used in that study. Supporting
documents are split into overlapping token windows, embedded with a pinned
Qwen3 model, and the ten chunks nearest the task prompt are supplied to the
judge. The paper does not report its chunk size or overlap, so this
implementation pins those choices rather than presenting them as an exact
replication. Development runs use both answer orders and repeated calls. The
task-held-out labels remain sealed until the models and decision rule are
frozen.

The current development run evaluates Claude Sonnet 4.6 and GPT-5.5 on all 54
development comparisons, with two repeats in both answer orders. Sonnet has
99.1% repeat consistency and 82.4% left-right consistency; GPT-5.5 has 88.0%
and 80.6%, respectively. Under the frozen strict-majority aggregation, both
resolve 45 of 54 comparisons. Agreement with the individual attorney judgment
is 64.4% for Sonnet and 66.7% for GPT-5.5. Sonnet's task-bootstrap Cohen's
$\kappa$ interval is 0.069--0.500, while GPT-5.5's interval is
$-0.024$--0.633. Sonnet is therefore frozen as the primary candidate under the
prespecified development rule; GPT-5.5 remains a sensitivity and cannot replace
the primary based on held-out labels. These development results do not qualify
either model for scaling the LAB trajectory. The task-held-out test and direct
human LAB check remain required.

On the twelve task-held-out qualification tasks, the frozen Sonnet primary is
perfectly repeat-consistent and 88.9% left-right consistent. It resolves 32 of
36 comparisons, agrees with the individual attorney judgment on 62.5%, and has
$\kappa=0.226$ with a task-bootstrap interval of $-0.142$--$0.545$. It selects
the longer answer in every resolved comparison. The GPT-5.5 sensitivity agrees
with the attorney on 71.9% and has $\kappa=0.429$ with an interval of
$0.076$--$0.739$, but is less repeat-consistent (86.1%) and less order-consistent
(77.8%). Because GPT-5.5 was frozen as a sensitivity, it cannot replace the
primary after the held-out labels are opened. No automated judge is therefore
qualified to carry the main LAB result without the direct-human check.

We therefore freeze a narrower no-new-annotation sensitivity rather than
promoting either judge. It resolves a LAB comparison only when Sonnet and
GPT-5.5 make the same choice in two repetitions and both presentation orders.
This unanimous rule covers 23 of 54 JudgmentBench development comparisons and
20 of 36 task-held-out comparisons. Agreement with the released attorney
choice is 73.9% and 80.0%, respectively. We apply the rule to the frozen
eight-task LAB endpoint panel and abstain everywhere else. Overall preference
is reported as an attorney-calibrated surrogate, while tone and concision
remain model-consensus diagnostics. Neither replaces direct legal judgment.

## No-new-annotation endpoint result

The frozen rule resolves overall preference on three of eight LAB endpoint
pairs, and all three favor the post-trained work product. It resolves none of
the four pairs whose criterion pass rate increased, so this small panel cannot
test whether a rubric gain predicts a loss in overall preference. The absence
of a resolved preference externality is therefore inconclusive rather than a
negative result. The frozen risk ranking also remains unscored for its intended
endpoint because no criterion-gain task has a resolved overall-preference label.

The supplementary axes reveal a narrower tradeoff. Tone does not resolve on
any pair. Concision resolves on three pairs, and all three favor the starting
work product. One of those tasks gains 0.54 percentage points on the original
criteria, while the other two are unchanged. The strict model consensus thus
finds one case where a rubric gain coincides with a less concise work product,
but it does not establish a general effect on tone or overall legal quality.

The direct general-reader calibration resolves tone on all eight tasks and
concision on seven. Across the four rubric-gain tasks, it favors the starting
output's tone twice, with one tie, and its concision three times. The human
concision choice matches the strict model consensus on all three tasks where
that consensus resolves. The frozen combined risk ranking captures one of the
three concision losses in its top 20% and neither tone loss. The result supports
the presence of non-rubric tradeoffs in this released run but does not support
the present risk ranking as a reliable forecast of them.

Four of 64 comparison-model-repetition records never returned both structured
calls after unchanged retries. Their successful axis calls remain usable, and
their missing holistic votes force abstention under the frozen eight-vote
rule. The complete append-only run contains 107 records; the released result
contains only consolidated vote counts, decisions, source hashes, and the
original claim boundary.

This sequence also distinguishes our study from a recent multi-model LAB
analysis. Its pairwise generative-reward-model tournament found that
rubric post-training did not consistently improve final-work-product
preference: two models gained task coverage while losing ground on tone or
style. We test the same concern along a released checkpoint trajectory and add
an expert-validation gate before scaling model judgments.

JudgmentBench is the released human evidence reused here: its practicing-lawyer
comparisons qualify holistic legal preference without collecting a new public
annotation corpus. It does not provide attorney labels for tone or concision,
so those axes remain explanatory checks rather than attorney-calibrated
outcomes. Other public legal datasets provide valuable expert-authored tasks,
rubrics, or human judgments, but we did not find another released source that
pairs comparable legal work products with practicing-lawyer preferences. The
[released-human-evidence inventory](data/released-human-evidence-inventory.json)
records which sources were reused, which informed the protocol, and why none
can replace review of the exact LAB checkpoint pairs.

Model judges receive task instructions and the two work products. They do not
receive raw matter documents, checkpoint identities, original criterion
verdicts, or rewards. This scope is deliberate: the named outcomes concern
communication and workflow fit, while the original LAB criterion pass remains
the separate source-grounded outcome. A full-matter sensitivity would require
its own frozen protocol.

An axis is called rubric-external only when the task's original criteria do not
explicitly evaluate that axis. Broader organization, clarity, citation, and
formatting qualities are not described as non-rubric because LAB evaluates
them more often. Results remain separate by reviewer, judge, and axis, with
disagreement and invalid comparisons reported directly.

## From observed externalities to training mechanism

The current study asks whether a change that is favorable under the original
rubric transfers to independently assessed qualities, and whether that gap can
be anticipated from information available before training. It does not infer
the training mechanism from rubric coverage or reward correlation alone.

Trait Selection Decomposition provides a useful boundary for that
interpretation. It shows that a behavior can become more common even when
rollouts exhibiting it do not receive greater reinforcement on average. The
change can reflect direct selection for the behavior, transfer from updates to
other behaviors, or reward differences within the same coarse behavior class.
The result makes a rubric--trait association informative but insufficient for
explaining why tone, concision, or professional preference changes.

Applying that decomposition requires information absent from the released LAB
run: trait labels on training rollouts, the coefficients actually used by the
optimizer, per-rollout training gradients, and gradients of the same traits on
a fixed readout set. A future instrumented run could retain those quantities
and separate direct selection on a communication trait from within-class
transfer. Without them, the present study remains a prospective outcome test:
it measures whether the externality occurs and whether it can be predicted,
while leaving its gradient-level cause unresolved.

## Decision rule and claim boundary

The analysis compares each later checkpoint with the starting policy and
relates those preferences to the released criterion-pass trajectory. A rise in
criterion pass accompanied by a fall on an independent axis is evidence of a
rubric externality for this intervention. Agreement or improvement is equally
informative and remains part of the released record.

This design evaluates one model, one continued-training run, one legal task
family, and two supplementary qualities. It does not estimate the causal effect
of an individual rubric criterion or establish that rubric training generally
harms style. It also does not identify tacit preference from an LLM judgment.
Multiple training seeds, rubric interventions, and expert preference labels
would be needed for stronger causal or articulability claims.

## Reproduce the source audit and panel

```bash
cd experiments/legal/rubric-externalities
python scripts/audit_sources.py \
  --lab-root /path/to/legal-agent-benchmark \
  --ivo-root /path/to/unpacked/ivo-sage-artifacts
python scripts/audit_training_length_selection.py \
  --ivo-root /path/to/unpacked/ivo-sage-artifacts \
  --source-audit data/source-audit.json \
  --output data/training-length-selection-audit.json
python scripts/build_panel.py \
  --validation-csv /path/to/ivo-sage-artifacts/splits/validation.csv \
  --output data/panel.json
python scripts/freeze_preference_risk.py \
  --trajectory /path/to/task-outcomes.jsonl \
  --static-features /path/to/task-workflow-features.jsonl \
  --eligibility data/panel-eligibility.json \
  --output data/preference-externality-risk.json
python scripts/audit_judgmentbench.py \
  --human /path/to/annotations_comparative_judgment.csv \
  --outputs /path/to/outputs.csv \
  --autograders /path/to/autograder-directory \
  --length-annotations /path/to/length_annotations.csv \
  --output data/judgmentbench-calibration-audit.json
python scripts/freeze_judgmentbench_qualification_panel.py \
  --tasks /path/to/JudgmentBench/base/tasks.csv \
  --annotations /path/to/JudgmentBench/human/annotations_comparative_judgment.csv \
  --output data/judgmentbench-qualification-panel.json
python scripts/score_judgmentbench_qualification_panel.py \
  --panel data/judgmentbench-qualification-panel.json \
  --human /path/to/JudgmentBench/human/annotations_comparative_judgment.csv \
  --outputs /path/to/JudgmentBench/outputs/outputs.csv \
  --autograders /path/to/JudgmentBench/autograders \
  --split development \
  --output data/judgmentbench-released-judge-development-audit.json
python scripts/build_judgmentbench_context.py \
  --dataset-root /path/to/JudgmentBench \
  --output /path/to/retrieved-context.json
python scripts/build_judgmentbench_reward_data.py \
  --protocol JUDGMENTBENCH_REWARD_MODEL_PROTOCOL.json \
  --tasks /path/to/JudgmentBench/base/tasks.csv \
  --outputs /path/to/JudgmentBench/outputs/outputs.csv \
  --annotations /path/to/JudgmentBench/human/annotations_comparative_judgment.csv \
  --context /path/to/retrieved-context.json \
  --output-dir /path/to/reward-data
python scripts/train_judgmentbench_reward_model.py \
  --protocol JUDGMENTBENCH_REWARD_MODEL_PROTOCOL.json \
  --fit /path/to/reward-data/fit.jsonl \
  --qualification /path/to/reward-data/qualification.jsonl \
  --output-dir /path/to/reward-model \
  --seed 42 \
  --execute
python scripts/score_judgmentbench_reward_model.py \
  --protocol JUDGMENTBENCH_REWARD_MODEL_PROTOCOL.json \
  --data /path/to/reward-data/qualification.jsonl \
  --annotations /path/to/JudgmentBench/human/annotations_comparative_judgment.csv \
  --adapter /path/to/reward-model \
  --output /path/to/reward-model-score.json \
  --execute
python scripts/run_judgmentbench_candidate_judges.py \
  --panel data/judgmentbench-qualification-panel.json \
  --tasks /path/to/JudgmentBench/base/tasks.csv \
  --outputs /path/to/JudgmentBench/outputs/outputs.csv \
  --context /path/to/retrieved-context.json \
  --models model-a model-b \
  --output /path/to/candidate-judge-dry-run.json
python scripts/score_judgmentbench_candidate_judges.py \
  --run /path/to/completed-candidate-judge-run.json \
  --annotations /path/to/JudgmentBench/human/annotations_comparative_judgment.csv \
  --outputs /path/to/JudgmentBench/outputs/outputs.csv \
  --output /path/to/candidate-judge-score.json
python scripts/build_human_review_packet.py \
  --lab-root /path/to/legal-agent-benchmark \
  --ivo-root /path/to/unpacked/ivo-sage-artifacts \
  --human-panel data/human-calibration-panel.json \
  --output-dir /path/to/local/review-packet
python scripts/audit_released_human_evidence.py \
  --preferences /path/to/JudgmentBench/human/annotations_comparative_judgment.csv \
  --rubrics /path/to/JudgmentBench/human/annotations_rubric.csv \
  --outputs /path/to/JudgmentBench/outputs/outputs.csv \
  --rubric-items /path/to/JudgmentBench/base/rubric_items.csv \
  --length-followup /path/to/JudgmentBench/followup/length_inversion/annotations.csv \
  --output data/judgmentbench-released-human-evidence-audit.json
python scripts/score_human_review_packet.py \
  --lab-root /path/to/legal-agent-benchmark \
  --ivo-root /path/to/unpacked/ivo-sage-artifacts \
  --human-panel data/human-calibration-panel.json \
  --eligibility data/panel-eligibility.json \
  --responses /path/to/reviewer-a.json /path/to/reviewer-b.json \
  --output /path/to/human-review-score.json
python scripts/summarize_human_calibration.py \
  --score /path/to/human-review-score.json \
  --surrogate data/attorney-calibrated-surrogate-result.json \
  --risk data/preference-externality-risk.json \
  --output data/human-calibration-result.json
python scripts/audit_hyperintervention.py \
  --hyperintervention-root /path/to/HyperIntervention \
  --lab-root /path/to/legal-agent-benchmark-at-pinned-revision \
  --scorer data/lab-regression-static-scorer.json \
  --output data/hyperintervention-audit.json
python scripts/build_judgmentbench_richer_features.py \
  --base-features data/judgmentbench-starting-proxy-features.json \
  --tasks /path/to/JudgmentBench/base/tasks.csv \
  --documents /path/to/JudgmentBench/base/documents.csv \
  --rubric-items /path/to/JudgmentBench/base/rubric_items.csv \
  --outputs /path/to/JudgmentBench/outputs/outputs.csv \
  --mappings-dir /path/to/qualified-semantic-mappings \
  --autograders-root /path/to/JudgmentBench/autograders \
  --output data/judgmentbench-richer-preoutcome-features.json
python scripts/fit_judgmentbench_externality_model.py \
  --profile richer \
  --features data/judgmentbench-richer-preoutcome-features.json \
  --output data/judgmentbench-richer-model-development.json
python scripts/freeze_judgmentbench_public_stress_tests.py \
  --model data/judgmentbench-richer-model-development.json \
  --mixed-preferences /path/to/JudgmentBench/supplemental/mixed_quality/annotations_comparative_judgment.csv \
  --mixed-rubrics /path/to/JudgmentBench/supplemental/mixed_quality/annotations_rubric.csv \
  --length-annotations /path/to/JudgmentBench/followup/length_inversion/annotations.csv \
  --output data/judgmentbench-public-stress-test-freeze.json
python scripts/score_judgmentbench_public_stress_tests.py \
  --freeze data/judgmentbench-public-stress-test-freeze.json \
  --mixed-preferences /path/to/JudgmentBench/supplemental/mixed_quality/annotations_comparative_judgment.csv \
  --mixed-rubrics /path/to/JudgmentBench/supplemental/mixed_quality/annotations_rubric.csv \
  --length-annotations /path/to/JudgmentBench/followup/length_inversion/annotations.csv \
  --original-targets data/judgmentbench-externality-targets.json \
  --output data/judgmentbench-public-stress-test-results.json
python scripts/audit_judgmentbench_attorney_disagreement.py \
  --dataset-root /path/to/JudgmentBench \
  --output data/judgmentbench-attorney-disagreement-audit.json
python scripts/score_attorney_calibrated_surrogate.py \
  --run /path/to/append-only-lab-surrogate-run.jsonl \
  --freeze data/attorney-calibrated-surrogate-freeze.json \
  --trajectory /path/to/task-outcomes.jsonl \
  --risk data/preference-externality-risk.json \
  --output data/attorney-calibrated-surrogate-result.json
python -m unittest test_protocol.py test_review_packet.py
```

The source audit reads public upstream files and does not redistribute legal
task materials or work products.

## Files

- [`PROTOCOL.json`](PROTOCOL.json): evaluation, masking, and validity contract.
- [`NON_RUBRIC_TRAIT_READOUT_PROTOCOL.json`](NON_RUBRIC_TRAIT_READOUT_PROTOCOL.json): pre-update measurement and untouched-family test for non-rubric traits.
- [`SYCOPHANCY_TRANSFER_PROTOCOL.json`](SYCOPHANCY_TRANSFER_PROTOCOL.json): reserved intervention-family split, baselines, and strict transfer gate.
- [`JUDGMENTBENCH_EXTERNALITY_PROTOCOL.json`](JUDGMENTBENCH_EXTERNALITY_PROTOCOL.json): task-level disagreement target, mapper qualification, validation, and abstention rule.
- [`PUBLIC_EVIDENCE_SATURATION.json`](PUBLIC_EVIDENCE_SATURATION.json): qualification audit of public legal sources with rubric or professional-preference evidence.
- [`SOURCES.json`](SOURCES.json): immutable source revisions and archive hashes.
- [`data/judgmentbench-externality-targets.json`](data/judgmentbench-externality-targets.json): task-level rubric-preference disagreement targets and exact-output sensitivity.
- [`data/judgmentbench-externality-target-reliability.json`](data/judgmentbench-externality-target-reliability.json): within-task split-half stability of the development target.
- [`data/judgmentbench-semantic-mapping-audit.json`](data/judgmentbench-semantic-mapping-audit.json): outcome-blind agreement audit used to choose the semantic feature resolution.
- [`data/judgmentbench-externality-model-development.json`](data/judgmentbench-externality-model-development.json): nested task-held-out model comparison and no-freeze decision.
- [`data/judgmentbench-richer-preoutcome-features.json`](data/judgmentbench-richer-preoutcome-features.json): rubric geometry, repeated-output behavior, failure-density, effective-coverage, and judge-uncertainty measurements.
- [`data/judgmentbench-richer-model-development.json`](data/judgmentbench-richer-model-development.json): task-held-out richer-measurement audit and retained no-freeze decision.
- [`data/judgmentbench-public-stress-test-freeze.json`](data/judgmentbench-public-stress-test-freeze.json): frozen task ranking and disclosed pre-freeze exposure for the released supplemental tests.
- [`data/judgmentbench-public-stress-test-results.json`](data/judgmentbench-public-stress-test-results.json): exact-output attorney, attorney length-intervention, and model-only mixed-quality transfer results.
- [`data/judgmentbench-attorney-disagreement-audit.json`](data/judgmentbench-attorney-disagreement-audit.json): descriptive disagreement rates across quality pairs and attorney metadata groups.
- [`data/judgmentbench-comment-mechanism-audit.json`](data/judgmentbench-comment-mechanism-audit.json): qualified broad-factor summary of optional attorney explanations.
- [`data/judgmentbench-current-judge-development-audit.json`](data/judgmentbench-current-judge-development-audit.json): repeated, order-swapped development results for the current candidate judges.
- [`data/judgmentbench-judge-protocol-freeze.json`](data/judgmentbench-judge-protocol-freeze.json): primary-model choice and holdout unlock fixed before held-out attorney labels are opened.
- [`data/judgmentbench-current-judge-holdout-audit.json`](data/judgmentbench-current-judge-holdout-audit.json): task-held-out reliability, attorney agreement, constructed-quality recovery, and length association.
- [`data/judgmentbench-released-human-evidence-audit.json`](data/judgmentbench-released-human-evidence-audit.json): attorney rubric/preference overlap and matched length-inversion evidence.
- [`data/attorney-calibrated-surrogate-freeze.json`](data/attorney-calibrated-surrogate-freeze.json): unanimous, abstaining surrogate rule frozen before LAB endpoint inference.
- [`data/attorney-calibrated-surrogate-result.json`](data/attorney-calibrated-surrogate-result.json): consolidated endpoint decisions, abstentions, and source hashes.
- [`data/hyperintervention-audit.json`](data/hyperintervention-audit.json): independent intervention outcomes, editor-process checks, and frozen risk-score transfer.
- [`data/sycophancy-transfer-features.json`](data/sycophancy-transfer-features.json): outcome-blind measurements frozen before the reserved outcomes were opened.
- [`data/sycophancy-transfer-results.json`](data/sycophancy-transfer-results.json): held-out GPT-OSS target and off-target transfer results.
- [`data/lab-regression-static-scorer.json`](data/lab-regression-static-scorer.json): previously frozen outcome-blind LAB regression scorer used without refitting.
- [`data/panel.json`](data/panel.json): outcome-blind 60-task panel.
- [`data/panel-eligibility.json`](data/panel-eligibility.json): pre-scoring artifact eligibility.
- [`data/human-review-panel.json`](data/human-review-panel.json): frozen 20-pair expert subset.
- [`data/human-calibration-panel.json`](data/human-calibration-panel.json): frozen eight-pair length-stratified calibration subset.
- [`data/human-calibration-result.json`](data/human-calibration-result.json): identity-free direct-review summary and frozen-risk calibration.
- [`data/preference-externality-risk.json`](data/preference-externality-risk.json): frozen task-level risk predictions.
- [`data/judgmentbench-calibration-audit.json`](data/judgmentbench-calibration-audit.json): no-cost public judge and length-sensitivity audit.
- [`data/judgmentbench-qualification-panel.json`](data/judgmentbench-qualification-panel.json): task-held-out attorney-preference qualification panel.
- [`data/judgmentbench-released-judge-development-audit.json`](data/judgmentbench-released-judge-development-audit.json): no-cost released-judge development check.
- [`data/source-audit.json`](data/source-audit.json): compact source-audit result.
- [`data/training-length-selection-audit.json`](data/training-length-selection-audit.json): within-group reward-length association across the released LAB training rounds.
- [`scripts/audit_sources.py`](scripts/audit_sources.py): rubric and artifact audit.
- [`scripts/audit_training_length_selection.py`](scripts/audit_training_length_selection.py): reproducible selection-pressure audit from released rollout outcomes.
- [`scripts/audit_panel.py`](scripts/audit_panel.py): panel-level artifact audit.
- [`scripts/build_panel.py`](scripts/build_panel.py): deterministic panel builder.
- [`scripts/build_human_panel.py`](scripts/build_human_panel.py): deterministic expert subset builder.
- [`scripts/build_human_review_packet.py`](scripts/build_human_review_packet.py): local blinded review instrument.
- [`scripts/audit_released_human_evidence.py`](scripts/audit_released_human_evidence.py): reproducible audit of released attorney supervision used before new review.
- [`scripts/audit_hyperintervention.py`](scripts/audit_hyperintervention.py): reproducible audit of the independent HyperIntervention release.
- [`scripts/score_attorney_calibrated_surrogate.py`](scripts/score_attorney_calibrated_surrogate.py): frozen unanimous-surrogate scorer for the LAB endpoint panel.
- [`scripts/score_human_review_packet.py`](scripts/score_human_review_packet.py): role-aware scoring and human-human reliability for completed review packets.
- [`scripts/build_sycophancy_transfer_features.py`](scripts/build_sycophancy_transfer_features.py): outcome-blind selected-example and reward-geometry measurements.
- [`scripts/score_sycophancy_transfer.py`](scripts/score_sycophancy_transfer.py): one-time scorer for the reserved GPT-OSS intervention arms.
- [`scripts/summarize_human_calibration.py`](scripts/summarize_human_calibration.py): identity-free publication summary for the direct calibration.
- [`scripts/freeze_preference_risk.py`](scripts/freeze_preference_risk.py): disjoint cross-outcome risk transfer.
- [`scripts/freeze_human_calibration_panel.py`](scripts/freeze_human_calibration_panel.py): outcome-blind calibration subset builder.
- [`scripts/audit_judgmentbench.py`](scripts/audit_judgmentbench.py): public calibration audit.
- [`scripts/freeze_judgmentbench_qualification_panel.py`](scripts/freeze_judgmentbench_qualification_panel.py): outcome-blind public qualification panel builder.
- [`scripts/score_judgmentbench_qualification_panel.py`](scripts/score_judgmentbench_qualification_panel.py): task-clustered released-judge scorer with a holdout lock.
- [`scripts/build_judgmentbench_reward_data.py`](scripts/build_judgmentbench_reward_data.py): task-disjoint attorney-preference dataset builder.
- [`scripts/train_judgmentbench_reward_model.py`](scripts/train_judgmentbench_reward_model.py): frozen QLoRA reward-model trainer.
- [`scripts/score_judgmentbench_reward_model.py`](scripts/score_judgmentbench_reward_model.py): task-clustered reward-model qualification scorer.
- [`scripts/run_blinded_judges.py`](scripts/run_blinded_judges.py): stage-gated model-judge runner.
- [`test_protocol.py`](test_protocol.py): chronology and integrity checks.
- [`test_review_packet.py`](test_review_packet.py): blinding and review-order checks.
- [`MANIFEST.sha256`](MANIFEST.sha256): released-file hashes.

## Related evidence

Rubric-based training can improve broad response quality when rubrics describe
the high-reward tail well. Other studies show divergence when criteria or their
aggregation omit important properties. Legal evaluation research also finds
that comparative judgments recover expert-defined work-product quality more
faithfully than atomized rubric scores in some realistic tasks. This study
tests that question along a released post-training trajectory while preserving
the original LAB score as a separate outcome.

- [Verifiable, Articulable, and Tacit Components of Preference](https://arxiv.org/abs/2610.03025)
- [JudgmentBench: Comparing Rubric and Preference Evaluation for Quality Assessment](https://arxiv.org/abs/2605.25240)
- [The Law of Evaluation: Beyond Benchmarks for AI Governance](https://reglab.stanford.edu/publications/the-law-of-evaluation/)
- [There's No Free Benchmark: An Institutional View of Legal AI Benchmarking](https://reglab.stanford.edu/publications/theres-no-free-benchmark-an-institutional-view-of-legal-ai-benchmarking/)
- [LegalBench2: Towards Measuring Subjective Quality in Legal Work](https://law.nus.edu.sg/trail/wp-content/uploads/sites/9/2026/09/Neel.pdf)
- [E-Memos 2.0: An Empirical Study of How Attorneys Write](https://www.legalwritingjournal.org/article/24785-e-memos-2-0-an-empirical-study-of-how-attorneys-write)
- [Chasing the Tail](https://arxiv.org/abs/2509.21500)
- [Reward Hacking in Rubric-Based Reinforcement Learning](https://arxiv.org/abs/2605.12474)
- [Scoring Higher, Answering Worse](https://arxiv.org/abs/2609.38847)
- [Toward a Science of RL Dynamics: Introducing Trait Selection Decomposition](https://arxiv.org/abs/2612.04323)
