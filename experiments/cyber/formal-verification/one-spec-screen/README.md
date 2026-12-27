# One-specification Vero screen

**Status:** the frozen screen (V4) is in the selection band. Most of its passes are on specifications that a
fixed proof also solves, so the training comparison that follows is judged on the specifications it does not.

The agentic Vero screen ([TRAINABLE_POLICY_SCREEN.md](../TRAINABLE_POLICY_SCREEN.md)) found that Qwen3.8-27B
almost never writes a proof when it is given a whole repository over many tool turns. This screen gives the same
model one specification per call: the specification, the implementation and the files they import. The model
decides whether to prove or disprove the specification and writes the proof in a single answer. A fast Lean
check scores the answer, and Vero's own extractor and evaluation runner confirm every pass.

Terms used below:

- **Trial:** one answer to one specification.
- **Pool repositories:** the 13 development repositories V4 measured.
- **Held-out repositories:** the 4 development repositories of the lifecycle panel, used for exploratory checks
  and kept out of training.
- **Mixed specification:** a specification whose trials include both a pass and a failure.

## Result

| Measurement | Repositories | Specifications | Trials per specification | Passed | Pass rate | Mixed |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| V4, frozen | 13 pool | 691 | 4 | 242 of 2,764 | 8.8% | 46 |
| Development check, exploratory | 4 held-out | 347 | 2 | 105 of 694 | 15.1% | 19 |

Mixed counts are not comparable across the two rows, because the rows use different numbers of trials per
specification.

Both runs used thinking off, temperature 0.7, top-p 0.8, top-k 20 and a 16,384-token cap. V4 had no
infrastructure failures, and Vero confirmed all 242 of its fast passes.

The interval for V4's pass rate depends on what is treated as independent:

- treating trials as independent (Wilson): 7.8% to 9.9%
- resampling specifications (bootstrap): 6.9% to 10.7%.

Trials of one specification are correlated, so the second is the more honest interval. Against the frozen rule
(pass rate at least 1%, at least 8 mixed specifications, at most 5% unscored trials), V4 shows usable signal.

The development check chose the operating point. On the 92 trials that both settings ran, thinking on passed 23
using 2.29 million generated tokens, and thinking off passed 17 using 0.22 million. Thinking off was chosen for
about a tenth of the tokens at a lower pass rate.

## Most passes need only a fixed proof

A single fixed proof introduces the variables and closes the goal by `rfl`:

```lean
repeat' (first | intro _ | apply And.intro)
all_goals rfl
```

[`fixed_proof_baseline.py`](code/fixed_proof_baseline.py) runs it on every specification with the frozen
checker. It proves 100 of the 691 pool specifications and 43 of the 347 held-out specifications. Many of these
specifications restate the reference implementation's own definition, for example
`impl.sll_insertTail l a = l ++ [a]`, though the 100 were not audited one by one. Below, **fixed-proof
specifications** are the ones it proves and **hard specifications** are the rest.

| Specifications | V4 passed | V4 pass rate | V4 mixed | Development passed | Development pass rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed-proof | 221 of 400 | 55% | 32 | 71 of 86 | 83% |
| Hard | 21 of 2,364 | 0.89% | 14 | 34 of 608 | 5.6% |

On the pool, the hard specifications' point estimate is below the 1% floor. Its specification-level interval,
0.42% to 1.44%, includes 1%. This split was made after the result and does not change the frozen decision.
The training comparison that follows is therefore judged on hard specifications.

The signal is also concentrated in a few repositories:

- **Pool, all specifications:** linked_list (164) and rsa (26) give 190 of the 242 passes. 56 of the 100
  fixed-proof specifications are in linked_list.
- **Pool, hard specifications:** rsa gives 15 of the 21 passes and 9 of the 14 mixed specifications.
- **Held-out, hard specifications:** arithmetic-v2 gives 33 of the 34 passes and 11 of the 12 mixed
  specifications.

Other features of the V4 answers:

- **Disproof:** the model rarely chose to disprove. 20 of 2,764 answers did, and none passed.
- **Taint:** of the 337 tainted answers, 293 use `admit` and 43 use `sorry` to give up.
- **Missing libraries:** a keyword search of the code blocks finds that 543 of the 1,213 compile errors use a
  keyword or tactic from Mathlib or Aesop, which these projects do not import. Examples are `lemma`, `aesop`,
  `norm_num` and `linarith`. In 296 of them a helper is declared with `lemma`.
- **Truncation:** 498 answers (18%) stopped at exactly 16,384 tokens.

## Disclosures

- **A thinking-on screen ran on the pool first.** V3 used the same 691 specifications with thinking on and a
  32,768-token cap. It was paused for cost after 261 trials, before V4 was frozen. Its status counts were last
  inspected at 110 trials, in completion order: 5 fast-check passes and 103 truncations. Later checks
  before the freeze looked only at the number of rows, though all 261 were on disk. At the freeze,
  thinking-off outcomes existed only for the held-out repositories, and V4's settings came from that
  development check. Of V3's 261 trials, 206 were truncated and 45 passed the fast check, 40 of them after the
  first 215 trials. They were never rechecked or regraded.
- **V1 was smaller than the V3 protocol says.** V1, the thinking-on development run on the held-out
  repositories, stopped after 92 trials, all of them arithmetic-v2 at sample index 0. The raw file has 97 rows
  because 5 infrastructure failures were retried. The V3 protocol describes V1 as stopped at 2 trials per
  specification (694 trials), which never happened. V1's passes in the matched comparison are fast-check
  passes, though Vero confirmed every thinking-off development pass.
- **The V4 protocol's wording is stale.** Its question, inherited from V3, calls the pool repositories ones
  "that no Anarres probe has measured". That was no longer strictly true once V3 had run.
- **Vero's regrade of failures is limited by design.** `regrade.py` samples failures only from compile errors,
  axiom violations, Lean timeouts and Lean crashes. The 100 sampled failures were all compile errors, and Vero
  agreed on all 100. No tainted, format-error or truncated trial was regraded.
- **The launcher is not committed.** It contains machine-specific paths. The protocol binds it by SHA-256, and
  it ran `run_v4.py` with `--samples 4 --max-tokens 16384 --no-thinking --temperature 0.7 --top-p 0.8
  --top-k 20`. The runner's own defaults differ. The committed rows confirm that reasoning was empty in all
  2,764 answers and that every truncation stopped at exactly 16,384 tokens.
- **`recount.py` was written after the freeze.** It was written before V4's first result. It shares no code with
  `analyze.py`, and the two agree.
- **The recheck ran at a different concurrency.** It ran 16 Lean checks at a time, where the protocol says 24.
  There were no Lean timeouts, so this changed nothing.
- **The taint rule has one known false positive.** It flagged one `aesop (add unsafe ...)` call as the
  forbidden `unsafe`. That answer would have failed anyway.

An independent reviewer checked the protocol digests and recounted every number with separate code. It
re-ran all 242 passes and confirmed that the statement guard names each task's own specification. It found no
infrastructure failure scored as a model failure.

## Choosing a policy to train

Before any small-model result existed, a rule was frozen to pick the training policy
([p2-selection-rule.json](protocols/p2-selection-rule.json)). It picks the smallest candidate, Qwen3-8B before
Qwen3-14B, whose development check passes at least 1% with at least 8 mixed specifications. If neither
qualifies, it falls back to Qwen3.8-27B with LoRA.

- **Qwen3-8B does not qualify.** It passed 1 of 694 development trials, with 1 mixed specification. 250 of its
  694 answers (36%) stopped at the 16,384-token cap, so the cap may have held it back.
- **The rule was amended after the 8B result.** At the project lead's request, the Qwen3-14B screen was stopped
  partway and none of its output was read
  ([p2-selection-amendment.json](protocols/p2-selection-amendment.json)). The policy is the rule's fallback,
  Qwen3.8-27B with LoRA. V4 had already measured that model on the pool.

## Next step

A two-arm GRPO comparison on Qwen3.8-27B with LoRA:

- **Arms:** one arm trains on all 691 pool specifications, the other on the 591 hard ones.
- **Recipe:** both use the NeMo RL GRPO settings of the
  [mathematics study](../../../mathematics/environment-utility/README.md), with three seeds each.
- **Evaluation:** both are judged on the 304 hard held-out specifications. The untrained model passes 5.6% of
  development trials there, almost all in arithmetic-v2.

The study's two pre-training measures differ sharply between the arms. Usable signal density is 5.27 for the
full pool against 1.68 for the hard pool. Effective coverage is 0.066 against 0.023. The protocol and its
prediction will be frozen before the first training step.

## Files

- **`code/`:** the code that ran or analysed the screens, kept byte for byte.
  [`test_frozen_code.py`](test_frozen_code.py) checks the files the V3 and V4 protocols bind, and the V4
  protocol's own digest. `controls.py`, `fixed_proof_baseline.py`, `freeze_v4.py` and `recount.py` are bound by
  no protocol. It includes:
  - task construction ([`build_tasks.py`](code/build_tasks.py)) and the checker ([`check.py`](code/check.py))
  - the runners, recheck, Vero regrade and analysis
  - the separate recount, the controls run before any model output, and the fixed-proof baseline.
- **`protocols/`:** V2 (superseded before it ran, so its code digests no longer match), V3 (thinking on, paused),
  V4 (frozen), and the policy rule with its amendment. The amendment refers to the rule by its path on the
  cluster, `dev/p2-selection-rule.json`.
- **`results/`:** one compact row per trial for V1, V3, V4 and both development checks, in completion order, plus the analyses and
  the fixed-proof baselines. Each row has the status, decision, tokens, Vero status, taint reason, whether the
  fixed proof solves the specification, and the keyword-search flags. The raw generations are not published.
- **Scripts and tests:** [`summarize.py`](summarize.py) regenerates every number above from these rows.
  [`test_check.py`](test_check.py) covers the checker's parsing, taint and slot logic.
