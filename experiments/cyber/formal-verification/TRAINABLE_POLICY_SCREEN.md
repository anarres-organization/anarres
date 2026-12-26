# Trainable starting-policy qualification

**Status:** Qwen3.8-27B was screened on 17 December 2026 and **does not pass**.
It proved 1 of 694 specification trials. Qwen4-35B-A3B was not screened, so
the qualification abstains for this agentic task format. The design below is
the one the screen ran under, committed before the screen started. See
[Result](#result).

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

The released harness `run_codex_sol_probe.py` 1.2.1 hard-codes GPT-5.6 Sol,
its reasoning effort, and OpenAI's endpoint. It also records the digest of the
model name rather than of the weights. Its validator pins its digest for the
released measurement, so it must not change.

[`run_open_policy_probe.py`](../../../data/formal-verification/vero/run_open_policy_probe.py)
leaves the harness byte-identical. It loads the harness and the sibling files
the harness executes only at their pinned digests, and it supplies the
harness's existing `responder` hook. It makes these changes:

1. The model name, loopback endpoint, sampling settings, thinking mode, engine
   installation, exact server command, engine environment variables, digests of
   the files the command names, context length, and chat template come from a
   frozen serving record. The record holds machine paths, so it stays with the
   run outputs and the committed result carries its digest. The served context
   window must be at least 196,608 tokens. That leaves headroom over the
   harness's own context estimate, which assumes 3.5 characters per token and
   can undercount Lean's Unicode.
2. Attempts run only when a gate receipt passed every check at the frozen
   thresholds and names the same serving record, harness, and wrapper and gate
   source digests. Before each attempt the wrapper checks the pinned files and
   the deployment, and stops the queue if either fails. The deployment check
   asks whether the GPUs hold only the server's processes, whether the server's
   process tree owns every socket on the endpoint's port, and whether the
   endpoint still serves the recorded model at the recorded length. While an
   attempt runs, a monitor repeats it every minute, and once more when the
   attempt ends. The monitor also reads the engine's token counters and fails
   when a request stays running across two straight intervals without a new
   token, which detects a hang within two to three minutes, because a hung engine still answers the model listing and keeps its
   GPU processes and socket. If any check fails, the attempt is recorded as an
   infrastructure failure, with the harness's own stop reason kept beside it,
   and the queue stops. The same holds for an attempt that ends at the wall
   limit after any model call ran slower than half the gate's minimum decode
   rate, that is 15 tokens per second, with two minutes allowed for reading the
   input. A call that failed counts as a full-length one. Each attempt record carries the weight digest, the
   receipt digest, and the source digests. The harness's own receipt still
   hashes the model name.
3. The harness records any responder error as an infrastructure failure. The
   responder raises on every response that the policy did not cause to end:
   - a tool call left as text in a message, or in reasoning when no call parsed
   - a response with no output, or without positive input and output token
     counts
   - a response that is not final, or is incomplete before reaching the
     per-call cap
   - output that stopped at a length limit below the per-call cap, such as the
     deployment's context window, a limit GPT-5.6 Sol never met
   - a complete tool call left as text in a response cut off at the cap, which
     an engine parser can produce when a later call is cut short. With thinking
     on, this applies only when the engine returned the reasoning separately,
     because otherwise the text may be unfinished thinking. The record's
     thinking setting must equal the template setting it sends, and a thinking
     deployment must launch with a reasoning parser.
   - a function call without a name or call identifier.

   An engine parser returns a call it cannot read as text, and the transcript
   cannot show whether the policy or the parser caused it. Such a call is
   therefore an infrastructure failure, even where GPT-5.6 Sol's interface
   would have returned an argument error to the policy. The record reports how
   often this happens. A candidate whose attempts keep failing this way stays
   incomplete under the first selection criterion, rather than being scored on
   the attempts that survive.
4. Output cut off at the per-call cap of 16,384 tokens is scored, whatever it
   left unfinished. GPT-5.6 Sol ran under the same scoring rule. Its records
   say `stop`, and these say `incomplete:max_output_tokens`.
5. A final turn with reasoning but no visible text is scored, as it was for
   GPT-5.6 Sol, and labelled `stop:no_text` so its frequency is reported.
6. Reasoning the policy will not see again is removed before the harness
   stores the response, so it does not count against the harness's context
   budget.
7. The serving record can append a fixed sentence to the developer prompt
   naming `native_decide` as disallowed, as the released measurement recommends
   for its successor.

Tests drive the harness's own agent loop through the wrapper against a
stand-in server, run the attempt queue with stand-in attempts and deployment
checks, and check the gate's functions directly.

Slowness shorter than the monitor's interval, or a server that slows without
failing a check, is caught only through the slow-call rule above. A hang that
begins in the last three minutes before the wall limit is caught by neither,
and costs the attempt at most those three minutes. Each attempt record lists its slow
calls, including those in attempts that ended for other reasons. The monitor
keeps running through grading, so a deployment fault after the last model call
also voids the attempt. That discards some valid attempts and never keeps an
invalid one.

The trusted axiom checker stays at its released version. It has one known
false negative: when a proof imports a task module that the proof file's own
imports never reach, a curator-declared axiom in that module is refused,
because the reference build never compiles the module. In the GPT-5.6 Sol
measurement this refused 5 of 2,776 specification trials and changed no gate.
A fix would change how the grader builds the reference, which is frozen. A
regrade of the affected Sol attempt with a candidate checker revision confirmed
this, so the screen keeps the released checker. Those refusals count as
failures, as they did for GPT-5.6 Sol, and are reported under their own
`axiom_recheck_failed` status.

One item remains before a freeze: the task-only containment negative controls
must be rerun on the new route.

The interaction budget stays the same as the GPT-5.6 Sol v2 measurement: at
most 100 agent turns, a 200,000 cumulative output-token stop, 5,400 wall
seconds, and 16,384 output tokens per call. Lean language-server tools are not
added, because GPT-5.6 Sol did not have them.

## Serving gate

Each candidate is served on dedicated GPUs by a pinned vLLM installation.
[`qualify_open_policy_serving.py`](../../../data/formal-verification/vero/qualify_open_policy_serving.py)
writes one receipt, and the deployment qualifies only when every check passes:

- the local model directory matches the record's weight digest
- the engine's installed distributions match the record's installation digest
  and engine version
- the server process runs the record's exact argument list from an executable
  inside that installation, with the record's values for every variable named
  `VLLM_`, `NCCL_`, `FLASHINFER_`, `TORCH_`, or `PYTORCH_`, for
  `CUDA_VISIBLE_DEVICES` and `CUDA_DEVICE_ORDER`, and for the Python path and
  library-loading variables, so a changed flag, a different environment, or an
  added chat-template override fails
- every file or directory the command names, other than its interpreter and
  the directory holding the model, matches its recorded digest. This covers
  files inside the engine's installation, relative paths resolved from the
  server's working directory, and paths inside JSON arguments. The
  installation digest lists distribution versions, not file contents, so an
  edited installed file that the command does not name would go undetected.
- the server's process tree owns every socket listening on the endpoint's port,
  so the checks below measure the recorded server
- the endpoint serves that directory under the record's name and context length,
  and exposes the engine's token counters that the monitor reads
- in each of three snapshots, every process on the declared GPUs belongs to the
  serving engine's process tree, and no more than 2 GiB of GPU memory is held by
  a process the host does not list
- in each of three fixture exchanges, the model returns one parsed
  `sandbox_execute` call whose multi-line Lean command, with Unicode, angle
  brackets, and quotes, arrives byte for byte, and the next turn accepts the
  returned items and the tool result
- a streamed response with at least 100,000 input tokens produces at least 90%
  of 16,384 requested tokens at 30 tokens per second or more, and does not stop
  at a length limit short of the request. A response the model ends on its own
  before 90% earns another try, up to three in all. A deployment that capped output on
  its own would otherwise turn every full-length policy response into an
  infrastructure failure. The wrapper refuses a receipt whose decode check ran
  with fewer requested tokens.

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

## Result

The screen ran on one H200 on 17 December 2026, from 04:07 to 06:05 UTC. It used
harness 1.2.1 (sha256 `0303f110…`), wrapper 1.3.0, and Qwen3.8-27B at revision
`37561816`. Thinking mode was on, with the model card's defaults. Before the
first attempt, the serving gate qualified the server: decode ran at 53.75 tokens
per second for a 16,384-token response on a 194,081-token input, against a 30
tokens per second minimum. The byte-exact fixture and GPU exclusivity checks
each passed three times. The containment controls passed 17 of 17 on the same
node.

| Repository | Attempts | Specifications proved | How the attempts ended |
| --- | ---: | ---: | --- |
| Arithmetic | 2 | 0 of 382 | Output cap reached, both |
| Verified Bitmasks | 2 | 1 of 248 | Turn limit, both |
| PrimePy | 2 | 0 of 18 | Output cap reached, both |
| PiggyBank | 2 | 0 of 46 | Output cap reached, both |

All eight attempts were scored, with no infrastructure, slow-call or deployment
faults. Against the selection rule:

1. Criterion 1 holds: eight of eight attempts were scored.
2. Criterion 2 fails: the pooled strict pass rate is 1 of 694 (0.14%), below the
   0.01 floor.
3. Criteria 3 and 4 fail: one specification group is mixed, against eight
   required.

The single passed specification is Verified Bitmasks `spec_bIF_split_concat`. It
survived the released axiom recheck, which replayed 248 theorems with no
downgrade. Every other trial was unfilled, so no attempt submitted a wrong proof.

Six attempts ended when one response used the whole 16,384-token output limit
without a tool call. The two Verified Bitmasks attempts used all 100 turns. In
the transcripts, the model read files, built the project, ran small `#eval`
experiments and searched the standard library, but it almost never edited a
proof. A larger output limit would address only the first failure.

Qwen4-35B-A3B was not screened. It needs a vLLM build newer than 0.35.0, and the
work moved to a one-specification task format instead. In that format, a policy
receives one theorem per call rather than a whole repository. The qualification
therefore abstains for the agentic format and selects no starting policy.

[`open-policy-screen.qwen3.8-27b.jsonl`](../../../data/formal-verification/vero/results/open-policy-screen.qwen3.8-27b.jsonl)
holds the eight attempt records, with per-specification grades, stop reasons,
token counts and the serving digests. The serving record and gate receipt hold
machine paths, so the records carry only their digests. All eight records were
recomputed from their per-specification grades and match.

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
