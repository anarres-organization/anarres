---
title: Research
description: Research notes from Anarres on measuring and comparing training environments.
hide:
  - toc
---

# Research

Anarres studies how training environments change downstream learning. Our research notes connect the questions behind the project to released experiments, including the results that worked and the failures that define where each method stops.

## Research program

<div class="anarres-research-program" markdown>

<section markdown>

### Measure experience

What can a starting model actually learn from each candidate? We qualify tasks
and feedback, then measure the learning opportunities produced under the
unchanged policy.

[How measurements stay domain-specific](../architecture/scientific-preservation.md)

</section>

<section markdown>

### Predict training value

Which environment or mixture is likely to improve the target at a fixed budget?
We test whether measurements made before training forecast later gains and when
uncertainty should force abstention.

[See the current domain evidence](../domain-support.md)

</section>

<section markdown>

### Find regressions

Where can training improve the average while making particular tasks or
behaviors worse? We study localized declines, failure modes, and the evidence
needed to predict them before training.

[Read the reproducibility standard](../standards/reproducibility.md)

</section>

</div>

## Latest research
