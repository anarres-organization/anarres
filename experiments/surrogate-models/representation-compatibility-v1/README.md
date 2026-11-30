# Representation compatibility and environment transfer

This retrospective development study asks whether a starting model's internal
representations improve cross-scale predictions of environment effects.

The test uses Marin's released Mochi-recipe scaling ladders and the matched
Paloma outcomes from the mixture-swap study. The d512 result is treated as
historical evidence. For each larger baseline model, hidden states are measured
on the same held-out Paloma text. A compact predictor then tests whether
cross-model representation compatibility improves prediction of which Paloma
sources improve or regress under the alternative environment.

This study does not use representation similarity as evidence by itself. The
feature advances only if it improves complete-scale holdouts over the existing
cross-scale baseline. Treatment checkpoints are excluded from prediction-time
features.

## Stages

1. **Runtime canary.** Load the released d512 baseline and treatment exports,
   verify their identities, and confirm that selected hidden states and logits
   can be reconstructed deterministically.
2. **Starting-policy extraction.** Extract hidden states from the baseline
   d512, d768, d1024, and d1536 models on a frozen Paloma panel. The treatment
   models are not read by the prediction path.
3. **Alignment.** Fit one PCA plus orthogonal Procrustes map on the fitting
   documents. Select the layer pair on a separate development partition and
   report per-source compatibility on untouched scoring documents.
4. **Utility ablation.** Compare the existing scale-transfer baseline with the
   same predictor plus representation-compatibility features. Each evaluation
   fold holds out an entire target scale.

The primary gate is improvement in source-macro direction accuracy without
worse allocation regret. Retrieval accuracy and reconstruction error are
diagnostics, not scientific endpoints.

## Inputs and outputs

[`PROTOCOL.json`](PROTOCOL.json) pins model and dataset revisions, partitions,
features, labels, and advancement gates. GPU extraction writes one NPZ artifact
per baseline model. [`fit_alignment.py`](fit_alignment.py) consumes two such
artifacts and produces the held-out compatibility record used by the utility
ablation. [`LITERATURE.md`](LITERATURE.md) records the evidence and limitations
that motivate the test. [`PANEL_RECEIPT.json`](PANEL_RECEIPT.json) records the
content digest and size of the frozen text-free panel.

No candidate training is required. The first canary uses two 0.6B exports; the
larger baseline models are opened only after the canary passes.

## Reproduce the extraction

Paloma requires accepting its publisher's dataset agreement. After accepting
the agreement and authenticating with `hf auth login`, build the frozen panel:

```bash
python experiments/surrogate-models/representation-compatibility-v1/prepare_panel.py \
  --work-directory .anarres/representation-compatibility-v1
```

The released Mochi ladder uses Marin's Hero architecture. Extract its hidden
states through the pinned Marin Megatron runtime rather than a generic
Transformers loader:

```bash
python experiments/surrogate-models/representation-compatibility-v1/extract_grug_megatron_activations.py \
  --model open-athena/Marin-Mochi-Ladder-Base-d512-H100 \
  --revision 476e1f7e063fdd0666f816ef2a1a3309c2942f66 \
  --panel .anarres/representation-compatibility-v1/panel.jsonl \
  --output .anarres/representation-compatibility-v1/d512.npz
```

Run the same command for each baseline model pinned in `PROTOCOL.json`. The
extractor checks the first example twice and refuses to write an artifact if
the captured hidden states are not byte-identical. It never reads a treatment
checkpoint. Equal-length token windows are processed in batches of 16 by
default; free-text canaries fall back to one example at a time.

The panel balances sources by tokens rather than native documents. Paloma
sources range from one long document to tens of thousands of short documents,
so the builder packs each source into non-overlapping 256-token windows before
selecting 64 fitting, 64 layer-selection, and 64 scoring windows. The two held-
out partitions are disjoint.
