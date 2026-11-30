#!/usr/bin/env python3
"""Extract residual-stream summaries from Hero checkpoints with Megatron-Bridge."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import skyrl_train.models.grug_megatron_bridge  # noqa: F401  # registers the bridge
import torch
from megatron.bridge import AutoBridge
from megatron.core import parallel_state
from megatron.core.transformer.enums import AttnBackend
from megatron.core.transformer.module import Float16Module
from skyrl_train.workers.megatron.bridge_provider_config import configure_bridge_provider
from transformers import AutoTokenizer


def load_panel(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    required = {"partition", "source_id", "example_id"}
    for index, row in enumerate(rows):
        missing = required.difference(row)
        if missing:
            raise ValueError(f"panel row {index} is missing {sorted(missing)}")
        has_text = isinstance(row.get("text"), str) and bool(row["text"].strip())
        token_ids = row.get("token_ids")
        has_tokens = (
            isinstance(token_ids, list)
            and bool(token_ids)
            and all(isinstance(token_id, int) for token_id in token_ids)
        )
        if has_text == has_tokens:
            raise ValueError(f"panel row {index} must contain exactly one of text or token_ids")
    return rows


def _captured_tensor(output: Any) -> torch.Tensor:
    value = output[0] if isinstance(output, tuple) else output
    if not isinstance(value, torch.Tensor):
        raise TypeError(f"decoder layer returned {type(value).__name__}, not a tensor")
    return value


def _summarize(state: torch.Tensor, final_tokens: int) -> np.ndarray:
    # Megatron layers use [sequence, batch, hidden]. The extractor processes one
    # unpadded document at a time, so the last positions are always valid.
    if state.ndim != 3 or state.shape[1] != 1:
        raise ValueError(f"unexpected decoder state shape {tuple(state.shape)}")
    start = max(0, state.shape[0] - final_tokens)
    return state[start:, 0, :].float().mean(dim=0).cpu().numpy()


def _initialize_model(model_id: str, revision: str):
    torch.cuda.set_device(0)
    with tempfile.NamedTemporaryFile(prefix="anarres-megatron-", delete=False) as rendezvous:
        rendezvous_path = rendezvous.name
    torch.distributed.init_process_group(
        "nccl", init_method=f"file://{rendezvous_path}", rank=0, world_size=1
    )
    parallel_state.initialize_model_parallel()
    try:
        bridge = AutoBridge.from_hf_pretrained(model_id, trust_remote_code=True, revision=revision)
        provider = bridge.to_megatron_provider()
        configure_bridge_provider(
            provider,
            tensor_model_parallel_size=1,
            pipeline_model_parallel_size=1,
            context_parallel_size=1,
            expert_model_parallel_size=1,
            expert_tensor_parallel_size=1,
            bf16=True,
        )
        # The experiment is inference-only. Auto permits the qualified cuDNN
        # backend on Blackwell hosts where the pinned FlashAttention wheel is
        # built for Hopper.
        provider.attention_backend = AttnBackend.auto
        provider.finalize()
        chunk = provider.provide_distributed_model(wrap_with_ddp=False, bf16=True)[0]
        model = chunk.module if isinstance(chunk, Float16Module) else chunk
        return model.eval(), rendezvous_path
    except Exception:
        parallel_state.destroy_model_parallel()
        torch.distributed.destroy_process_group()
        Path(rendezvous_path).unlink(missing_ok=True)
        raise


def extract(
    *,
    model_id: str,
    revision: str,
    tokenizer_id: str,
    tokenizer_revision: str,
    panel_path: Path,
    output_path: Path,
    maximum_tokens: int,
    final_tokens: int,
    verify_repeatability: bool,
) -> dict[str, object]:
    torch.manual_seed(0)
    torch.backends.cuda.matmul.allow_tf32 = False
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_id, revision=tokenizer_revision)
    model, rendezvous_path = _initialize_model(model_id, revision)
    layers = list(model.decoder.layers)
    rows = load_panel(panel_path)

    def run_row(row: dict[str, Any]) -> np.ndarray:
        if "token_ids" in row:
            if len(row["token_ids"]) > maximum_tokens:
                raise ValueError(
                    f"panel row {row['example_id']} contains more than {maximum_tokens} tokens"
                )
            tokens = torch.tensor([row["token_ids"]], dtype=torch.long, device="cuda")
        else:
            tokens = tokenizer(
                row["text"],
                return_tensors="pt",
                truncation=True,
                max_length=maximum_tokens,
                add_special_tokens=True,
            )["input_ids"].cuda()
        position_ids = torch.arange(tokens.shape[1], device="cuda").unsqueeze(0)
        captured: list[torch.Tensor] = []
        hooks = [
            layer.register_forward_hook(
                lambda _module, _inputs, output: captured.append(_captured_tensor(output).detach())
            )
            for layer in layers
        ]
        try:
            with torch.inference_mode():
                model(tokens, position_ids, None)
        finally:
            for hook in hooks:
                hook.remove()
        if len(captured) != len(layers):
            raise RuntimeError(f"captured {len(captured)} of {len(layers)} decoder layers")
        return np.stack([_summarize(state, final_tokens) for state in captured])

    try:
        activation_rows = []
        first = None
        for index, row in enumerate(rows):
            summary = run_row(row)
            if index == 0:
                first = summary
                if verify_repeatability:
                    repeated = run_row(row)
                    if not np.array_equal(summary, repeated):
                        difference = float(np.max(np.abs(summary - repeated)))
                        raise RuntimeError(
                            "hidden-state extraction is not byte-deterministic; "
                            f"maximum absolute difference={difference}"
                        )
            activation_rows.append(summary)
        if first is None:
            raise ValueError("the panel is empty")
        activations = np.stack(activation_rows)
    finally:
        parallel_state.destroy_model_parallel()
        torch.distributed.destroy_process_group()
        Path(rendezvous_path).unlink(missing_ok=True)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output_path,
        activations=activations,
        partition=np.asarray([row["partition"] for row in rows]),
        source_id=np.asarray([row["source_id"] for row in rows]),
        example_id=np.asarray([row["example_id"] for row in rows]),
    )
    result: dict[str, object] = {
        "artifact": "anarres_grug_megatron_activation_record_v1",
        "model_id": model_id,
        "revision": revision,
        "tokenizer_id": tokenizer_id,
        "tokenizer_revision": tokenizer_revision,
        "panel_sha256": hashlib.sha256(panel_path.read_bytes()).hexdigest(),
        "examples": len(rows),
        "hidden_state_count": int(activations.shape[1]),
        "hidden_size": int(activations.shape[2]),
        "maximum_tokens": maximum_tokens,
        "final_tokens": final_tokens,
        "repeatability_check": "byte_exact" if verify_repeatability else "not_run",
        "output_sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
    }
    output_path.with_suffix(".receipt.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--tokenizer", default="marin-community/marin-tokenizer")
    parser.add_argument("--tokenizer-revision", default="a5ca45f2feb6c959bd87b81689aa7279b5bdcaa2")
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--maximum-tokens", type=int, default=512)
    parser.add_argument("--final-tokens", type=int, default=32)
    parser.add_argument("--skip-repeatability-check", action="store_true")
    args = parser.parse_args()
    result = extract(
        model_id=args.model,
        revision=args.revision,
        tokenizer_id=args.tokenizer,
        tokenizer_revision=args.tokenizer_revision,
        panel_path=args.panel,
        output_path=args.output,
        maximum_tokens=args.maximum_tokens,
        final_tokens=args.final_tokens,
        verify_repeatability=not args.skip_repeatability_check,
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
