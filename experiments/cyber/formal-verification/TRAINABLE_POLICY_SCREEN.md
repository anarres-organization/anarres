# Trainable starting-policy qualification

**Status:** draft for review. Nothing here is frozen, and no attempt has run
under this design.

GPT-5.6 Sol passes the Vero support and readiness gates, but it is a hosted
model and cannot be trained in this study. The prospective environment test in
issues #25 and #26 needs a starting policy that can be both measured and
trained. This qualification tests two open-weight candidates and selects at
most one, or abstains.

In this record, a policy has **support** on a repository when at least one of
its specifications passes strict grading there. A specification group is
**mixed** when it passes in some attempts and fails in others.

## Question

Does Qwen3.8-27B or Qwen4-35B-A3B produce enough mixed, non-saturated strict
outcomes on Vero development tasks to justify the 32-attempt repeated
measurement that a starting policy must pass before training?

## Candidates

The study can hold two 183 GB B200 GPUs on one node and up to three 80 GB GPUs
on another. A policy is eligible for selection only when a training route on
that hardware has been named and tested.

| Candidate | Size | Weights | Role |
| --- | --- | --- | --- |
| Qwen3.8-27B (Apache-2.0), revision `37561816e66b5b9153b1b64c10968c18c1e6f4a0` | 27B dense | Local copy verified, 18 of 18 shards | Eligible. Parameter-efficient training on one or two B200s is the intended route and must be tested before the repeated measurement. |
| Qwen4-35B-A3B (Apache-2.0), revision `c93e56b88723044caa5fb44d752795e41f7a0cc8` | Mixture of experts with hybrid linear and sparse attention. The checkpoint holds 56.8B parameters, including per-layer n-gram embeddings. | Released 3 December 2026 | Eligible once a parameter-efficient training route for this architecture is tested. vLLM registers the architecture only after release 0.35.0, so serving needs a digest-pinned build. |
| Leanstral 1.5 (Apache-2.0) | 119B total, 6B active | Local copy | Optional reference. LoRA might fit on two B200s, but no route has been tested, so it cannot be selected. |
| DeepSeek-V4-Flash (MIT) | 284B total, 13B active | Not downloaded | Not planned |
| GLM-5.2 (MIT) | 744B total, 40B active | Not downloaded | Excluded. It cannot be served on the available hardware. |

No released evidence reports a Vero or repository-scale Lean result for either
eligible candidate. They are chosen because they are the strongest open models
the study can train. The only open model with a published Vero result,
DeepSeek-V4-Flash, fully solves none of the 43 tasks with its official coding
agent and 6 of 43 under the CoCo-Prover orchestration
([arXiv:2610.09681](https://arxiv.org/abs/2610.09681)). A full solve requires
every specification in a task, which is stricter than the specification-level
outcomes this qualification measures. An abstention is still a plausible
outcome.

## Harness

The released harness `run_codex_sol_probe.py` 1.2.1 cannot serve an open
model at its released digest. It hard-codes the model name, the reasoning
effort, and OpenAI's endpoint, and it requires an OpenAI key. It sends no
sampling parameters, and it records the digest of the model name string rather
than of the weights. The qualification therefore needs a new harness version
that changes only the following:

1. the model name, endpoint, and credentials come from a frozen serving record
2. sampling parameters are sent explicitly from that record
3. the model digest is the local artifact digest
4. a response with unparsed tool-call text, an unsupported role, or an invalid
   reasoning item ends the attempt as an infrastructure failure, never as a
   policy stop
5. the task prompt names `native_decide` as disallowed, as the released
   measurement recommends for its successor.

The checker's trusted-axiom import closure must also include the
`Impl.BitFieldsAxioms` module before the queue runs, so that a curator-declared
axiom is not refused. Each change makes a new hash-pinned harness or checker,
so the task-only containment negative controls must be rerun on the new route.

The interaction budget stays the same as the GPT-5.6 Sol v2 measurement: at
most 100 agent turns, a 200,000 cumulative output-token stop, 5,400 wall
seconds, and 16,384 output tokens per call. Lean language-server tools are not
added, because GPT-5.6 Sol did not have them.

## Serving gate

Each candidate is served on one dedicated B200 by a digest-pinned vLLM build,
using the model's upstream chat template. Before any attempt, the serving
record must show:

- the launch flags, model revision, and local artifact digest
- no other process resident on the GPU
- a fixture exchange that returns a parsed tool call, accepts the developer
  role, and accepts returned reasoning items
- a single-stream decode rate of at least 30 tokens per second with 100,000
  input tokens in context.

The decode gate matters because the harness allows 1,800 seconds per model
call. A full-length 16,384-token response at 30 tokens per second takes about
nine minutes. That leaves room for several such calls within the wall limit
and keeps a request timeout from deciding an attempt.

## Design

Each candidate receives eight attempts: two independent proof-mode attempts on
each repository in the GPT-5.6 Sol measurement (PrimePy, PiggyBank, Arithmetic,
and Verified Bitmasks). In that measurement, PrimePy and PiggyBank saturated
and Arithmetic and Verified Bitmasks carried every mixed group. Two attempts
per repository make mixed groups observable. Code-and-proof mode joins the
later repeated measurement.

Each attempt gets at most one infrastructure retry under a fresh run identity,
as in the GPT-5.6 Sol protocol. The worst case is 24 GPU-hours of model time
per candidate, with retries, plus grading.

The record reports each attempt's stop reason. If most attempts end at the wall
limit rather than the turn limit, the result describes a wall-bound budget,
which differs from the turn-bound GPT-5.6 Sol measurement.

## Selection rule

The rule reuses the thresholds of the released analysis contract. A candidate
**passes** when all of the following hold:

1. all eight attempts have a scored or integrity-failure receipt after retries
2. the pooled strict pass rate across graded specification trials lies between
   0.01 and 0.80
3. at least eight specification groups are mixed, spread over at least two
   repositories
4. at least eight mixed groups remain after leaving out any one repository.

If criterion 1 fails, that candidate's result is **incomplete**. That is an
infrastructure outcome, not evidence about the policy. If only one candidate
passes, it is selected. If both pass, the rule selects the one with more mixed
groups after leaving out its strongest repository. On a tie it selects
Qwen3.8-27B, whose dense architecture has the more established training
support. If neither passes, the qualification **abstains**. The rule stays
fixed after outcomes are visible.

A selected policy proceeds to a separately frozen 32-attempt repeated
measurement in both modes under the GPT-5.6 Sol v2 design. The qualification
does not rank environments, estimate reliability, or authorize training.

## Decisions before freezing

1. **Reasoning mode.** The healthcare study pins Qwen3.8-27B in non-thinking
   mode with temperature 0.7 and top-p 0.8. Both candidates ship thinking-mode
   defaults of temperature 1.0, top-p 0.95, and top-k 20. Qwen4 also exposes a
   reasoning-effort setting and defaults to high. Vero is an agentic proof
   task, and GPT-5.6 Sol ran at its highest reasoning setting, so thinking mode
   is the closer match.
2. **Leanstral reference.** Whether to spend up to 48 GPU-hours on two B200s
   running Leanstral as an unselectable reference.
3. **Fallback after an abstention.** One option is supervised warm-starting of
   Qwen3.8-27B on GPT-5.6 Sol's development transcripts. That would be a new
   starting policy with its own protocol, and it first needs a check of the
   provider's terms on training with model outputs.
