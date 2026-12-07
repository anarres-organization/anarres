---
title: What Makes a Training Environment Valuable?
date: 2026-12-07
authors:
  - anarres
readtime: 5
description: How measurements from a starting model can forecast gains, regressions, and uncertainty before a full training run.
hide:
  - navigation
  - toc
---

AI systems can now generate mathematical problems, code tasks, simulated robot trajectories, proof attempts, and candidate scientific structures at a scale that human data collection cannot match. This abundance creates a new bottleneck. Teams can produce far more candidate experience than they can afford to train on and evaluate.

<!-- more -->

The resulting question is simple to state and expensive to answer:

<p class="anarres-article-question">Given a starting model, a target evaluation, a training budget, and several qualified environments, which environment should the model learn from next?</p>

Anarres is an open research program built around that decision. It measures how a starting model interacts with candidate environments, then tests whether those measurements predict downstream gains, regressions, and failure modes before the full training budget is spent.

## The decision before training

Environment qualification establishes whether training experience is usable. Tasks must execute, rewards must reflect the intended objective, and infrastructure failures must remain separate from model failures. Several qualified environments can still produce sharply different outcomes under the same trainer and compute budget.

In our [controlled mathematical-reasoning study](https://github.com/anarres-organization/anarres/tree/main/experiments/mathematics/environment-utility), changing only the prompt distribution shifted held-out pass@1 accuracy by as much as 11.4 percentage points at a matched generated-token budget. Equal compute improved one policy and degraded another. Starting accuracy and reward variation alone did not explain the difference.

Environment value depends on the decision being made. A task that creates useful variation for one model may already be solved by another or remain beyond its reach. The training procedure can also discard apparent signal through loss masks, long responses, invalid rewards, or concentration on a small fraction of tasks. Value therefore depends on the starting model, the target, the training procedure, and the available budget.

## Measuring value before observing outcomes

Anarres begins with repeated attempts from the unchanged starting model. The model remains fixed during these probes, so no reinforcement-learning update occurs. The resulting record shows what experience each candidate environment produces before training begins.

The measurements remain native to each domain. Mathematical reinforcement learning can measure how much learning signal survives per generated token and how broadly that signal is distributed across prompts. Coding may require executable correctness, repository context, and tool reliability. Robotics depends on state coverage, task success, and embodiment. Scientific environments require target-specific validity and acquisition cost. The decision process is shared, while the measurements remain specific to the work being evaluated.

The procedure is prospective, meaning that the prediction is fixed before the corresponding training outcomes are opened. We qualify candidates, measure them under the starting model, freeze a forecast or abstention decision, and score it only after matched training runs are complete. This ordering matters because a retrospective fit can explain an observed result without predicting a new one.

## What the evidence currently shows

Our four-scale mathematical study provides the cleanest test of this idea. We ran 32 controlled Qwen3 training trajectories from 1.7B to 14B parameters while varying the prompt environment and holding the trainer fixed. An initial forecast trained on 1.7B and 4B preserved some ranking information but missed all three best-environment decisions at 8B. We scored that miss, revised the measurements, and froze the new predictor before inspecting the 14B outcomes.

On the untouched 14B test, the revised predictor reached 2.29 percentage-point curve RMSE and 77.8% pairwise rank accuracy. Its observed uncertainty range contained 11 of 12 environment-by-budget averages. Choosing the forecasted environment instead of the observed best cost 0.29 points on average. Simple rules remained competitive on the three discrete choices, so the strongest result is prospective curve prediction within this controlled four-environment design.

<figure class="anarres-article-figure">
  <img src="../../assets/research/prospective_8b_14b.png" alt="Prospective utility predictions at 8B and 14B. The 8B test shows poor calibration, while the revised frozen model follows the untouched 14B curves more closely." loading="lazy">
  <figcaption>The initial 8B test exposed a calibration failure. After that result was scored, the revised model was frozen before the 14B outcomes were opened. The 14B test improved both curve error and uncertainty coverage.</figcaption>
</figure>

The broader Anarres program reuses this discipline while preserving each domain's scientific contract. [Released studies](https://github.com/anarres-organization/anarres#research-program) examine source ordering and regression risk in coding, frozen decisions across robotics environments, uncertainty-aware acquisition in molecular design, and task-level harm in legal and materials settings.

These results include misses as well as successes. A frozen uniform mixture fell outside the ordering learned from the four mathematical environments, and a prospective materials selector missed its best candidate. Other studies abstained because the evidence did not separate the available choices. A useful measurement layer must identify when its representation does not support a confident decision.

## Why synthetic data makes this urgent

Synthetic data lowers the cost of creating candidate environments without establishing which candidates will teach the desired behavior. As generation becomes cheaper, full training and evaluation become the scarce resources. Teams must decide which tasks to retain, which environments to combine, and which apparent gains may arrive with regressions elsewhere.

This changes how training experience should be valued. Dataset size, task difficulty, and surface realism describe an environment, but none determines its utility alone. The relevant quantity is the improvement an environment produces on the intended target at a fixed budget, together with the regressions, uncertainty, and failure modes introduced along the way.

A reliable estimate of value could guide environment design and compute allocation. It could also create a feedback loop: generate candidate experience, measure it under the current model, select or revise promising environments, train, and repeat as the model changes.

## The present boundary and the next test

The current evidence supports environment decisions under explicit models, targets, budgets, and measurement definitions. A universal score remains an open question. The strongest prospective result comes from a controlled mathematical design. Several broader results remain retrospective or rely on domain-specific models. Measurement also has a real cost, and training variation can overwhelm small predicted differences.

The next decisive test is an independently constructed candidate set whose design does not depend on this measurement framework. Anarres should measure those environments without opening their downstream outcomes, freeze a ranking or abstention decision, and score it after matched runs complete. The test succeeds only if it improves the existing decision process after accounting for measurement cost and uncertainty.

Self-improving systems need more than a way to generate new experience. They also need a way to determine which experience is worth learning from, what it is likely to change, and when the available evidence is too weak to justify another training run.

<footer class="anarres-article-footer" markdown>
Anarres is an open-source research program for measuring and comparing training environments before committing the full training budget. Explore the [project](https://anarres.world/), [released evidence](https://github.com/anarres-organization/anarres#research-program), and [open-source toolkit](https://github.com/anarres-organization/anarres).
</footer>
