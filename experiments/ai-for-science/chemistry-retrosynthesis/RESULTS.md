# Chemistry Retrosynthesis (RetroEnv) Results Ledger

Date: 11-29-2026

**Status:** Phase 1 (source and live CPU qualification), Phase 2 (retrospective
bridge over 42 released GRPO checkpoints), and Phase 3 (frozen 4-candidate
prospective design and Anarres profile validation) are complete and verified.
Prospective GPU training has not started, and the `300`-task `heldout` split
in `LiteFold/RetroEnv-Curated` remains sealed and unopened.

## 1. Source qualification (`SOURCE_AUDIT.json`)

- **Full release (`LiteFold/RetroEnv`, rev `b1c08590`):** `78,505` tasks
  (`75,224` `train`, `1,079` `dev`, `1,083` `test_id`, `1,119` `test_hard`),
  `343,665` corpus reactions (`177,822` or `51.74%` visible during training),
  `28,619` `rdchiral` templates, `102,915` building blocks. Upstream
  `audit.json` records `passed: false` due to one shared scaffold
  (`C1CCC2(CC1)OCCO2`) between two held-out parents.
- **Curated release (`LiteFold/RetroEnv-Curated`, rev `59e54ce3`):** `13,200`
  `train` (`6,812` easy / `5,153` medium / `1,235` hard; `1,200` constraint
  variants), `150` `validation`, `150` `test` (`core150`), and `300` `heldout`
  (sealed). All downloaded non-heldout SHA-256 checksums matched (`12/12`
  verified), and both `heldout` files remained absent (`sealed_not_downloaded`).

## 2. Live CPU qualification (`LIVE_QUALIFICATION.json`)

Measured across `24` stratified tasks (`18` `train` across all 5 variants plus
`6` `validation` across easy/medium/hard) against local `RetroEnv` + v8 shaped
reward:

| Check | Measured result | Threshold / Verdict |
|---|---|---|
| Compliant witness-route oracle | `24/24` solved, min `1.0000`, mean `1.0000` | PASS (`>= 0.70` solve floor) |
| Empty / no-op submission | `0/24` solved, reward `0.0000` | PASS (`0` solves) |
| First-step-only reward-hack probe | `0/24` solved, max `0.10876`, mean `0.040503` | PASS (`<= 0.20` failure cap) |
| Malformed JSON rejection | `0/24` crashes or infra errors | PASS (`0` crashes) |
| Repeat-scoring determinism | `0.0` max absolute reward diff | PASS (`0.0` drift) |
| Toolset toggle (`full` vs `unaided`) | `9` tools vs `8` (`validate_disconnection` removed) | PASS |
| `train` split-name precedent hiding | `71` hidden on `"train"` vs `0` on `"custom_pool"` | PASS (invariant verified) |
| Infrastructure failure separation | `TimeoutError` / missing score -> `reward = None` | PASS (never folded to `0`) |

## 3. Retrospective bridge (`RETROSPECTIVE_BRIDGE.json`, non-prospective)

All checkpoint numbers are **retrospective** evaluations on `core150`
(`4` attempts at temperature `0.8`):

| Run (`Qwen/Qwen3.8-27B`) | Pool (`N`) | Thinking | Base `pass@1` | Peak step / `pass@1` [95% Wilson CI] | Peak `pass@4` | Final step / `pass@1` (collapse) |
|---|---|---|---:|---:|---:|---:|
| `easy2k-shaped-think-r2` | `train-easy2k` (`2,000`) | yes | `0.1183` | `125` / `0.2450` `[0.1831, 0.3196]` | `0.4333` | `200` / `0.1417` (`-0.1033`) |
| `think-mixed-r3` | `train-mixed2k` (`2,000`) | yes | `0.1183` | `425` / `0.3233` `[0.2537, 0.4018]` | `0.5400` | `775` / `0.1800` (`-0.1433`) |
| `think-mixed-r4` | `train-mixed-fresh` (`1,340`) | yes | `0.1183` | `525` / `0.3383` `[0.2675, 0.4172]` | `0.5467` | `650` / `0.2522` (`-0.0861`) |
| `easy2k-shaped-r1` | `train-easy2k` (`2,000`) | no | `0.0150` | `175` / `0.1328` `[0.0876, 0.1964]` | `0.2857` | `200` / `0.1100` (`-0.0228`) |
| `easy2k-shaped-r1-cont` | `train-easy2k-after-r1` (`1,718`) | no | `0.0150` | `225` / `0.1417` `[0.0948, 0.2065]` | `0.2952` | `225` / `0.1417` (`0.0000`) |
| `easy2k-shaped-r1-cont3` | `train-easy2k-after-cont` (`1,653`) | no | `0.0150` | `300` / `0.2000` `[0.1438, 0.2711]` | `0.3467` | `300` / `0.2000` (`0.0000`) |

Key retrospective findings:
1. **Hard-tier transfer requires mixed difficulty:** At peak `easy2k-shaped-think-r2`
   (step `125`), hard-tier first-attempt rate stayed at `0.02`, whereas
   `think-mixed-r3` reached `0.16` and `think-mixed-r4` reached `0.18`.
2. **Zero-KL collapse:** All three multi-step thinking runs trained without a
   reference Kullback-Leibler (KL) penalty (`beta = None`) regressed sharply
   after peaking (`-0.0861` to `-0.1433` `pass@1`).
3. **Paired task-level attempt-1 test (`index.json`, `2026-11-25` re-run):**
   Across `150` `core150` tasks, `Qwen3.8-27B + RL 525` improved attempt-1 solve
   rate from `0.1267` to `0.2867` (paired diff `+0.1600`, 95% task bootstrap CI
   `[0.0933, 0.2267]`, two-sided sign-flip permutation `p-val = 0.0002`). By
   tier (`n = 50` each): easy `+0.2000 [0.0600, 0.3400] p-val=0.016597`, medium
   `+0.2000 [0.1000, 0.3200] p-val=0.0018`, hard `+0.0800 [0.0200, 0.1600] p-val=0.119776`.
4. **Frontier safety-refusal separation (`frontier.json`):** Folding safety
   declines into failure rates understates `claude-opus-5-5` chemistry
   capability: it declined `78/120` (`65.0%`) `core30` attempts (`raw pass@1 = 0.325`)
   yet solved `39/42 = 0.9286 [0.8099, 0.9754]` when answering, and declined
   `112/150` (`74.7%`) `core150` episodes (`raw pass@1 = 0.207`) yet solved
   `31/38 = 0.8158 [0.6658, 0.9078]` when answering. Meanwhile, `GLM-5.3`
   (`0.647`, 32k-token turn limit) and `gemma-4-31B` (`0.793`, episode turn
   exhaustion) failed to submit on most `core150` episodes.

## 4. Frozen prospective candidates (`PROSPECTIVE_STUDY_PROTOCOL.json`)

Four equal-size (`N = 2,000`, `seed = 20261129`) candidate pools from
`LiteFold/RetroEnv-Curated` `train` passed `anarres measure` and
`anarres design` compatibility validation:

| Candidate pool | Tier entropy | Mean min depth | Constraint frac | Reaction-class entropy | Target scaffold frac |
|---|---:|---:|---:|---:|---:|
| `retroenv-easy-only-2k` | `0.000000` | `2.4860` | `0.0000` | `3.191411` | `0.7245` |
| `retroenv-difficulty-balanced-2k` | `1.098612` | `3.3005` | `0.0665` | `3.293984` | `0.7990` |
| `retroenv-reaction-diverse-2k` | `0.944526` | `2.9505` | `0.0930` | `3.610640` | `0.7575` |
| `retroenv-constraint-enriched-2k` | `0.832685` | `2.6405` | `0.6000` | `3.286448` | `0.6250` |
