#!/usr/bin/env python3
"""Train one frozen JudgmentBench reward-model seed with TRL."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    protocol = json.loads(args.protocol.read_text())
    if protocol.get("status") != "FROZEN_PENDING_EXECUTION":
        raise ValueError("reward-model protocol is not frozen for execution")
    model = protocol["model"]
    if args.seed not in model["seeds"]:
        raise ValueError("seed is outside the frozen protocol")

    run = {
        "artifact": "JUDGMENTBENCH_REWARD_MODEL_RUN_V1",
        "status": "DRY_RUN" if not args.execute else "STARTED",
        "base_model": model["base"],
        "base_model_revision": model["revision"],
        "seed": args.seed,
        "fit": str(args.fit),
        "qualification": str(args.qualification),
        "output_dir": str(args.output_dir),
        "recipe": model,
    }
    if not args.execute:
        print(json.dumps(run, indent=2, sort_keys=True))
        return

    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoTokenizer, BitsAndBytesConfig
    from trl import RewardConfig, RewardTrainer

    data = load_dataset(
        "json",
        data_files={"train": str(args.fit), "eval": str(args.qualification)},
    )
    tokenizer = AutoTokenizer.from_pretrained(
        model["base"],
        revision=model["revision"],
        trust_remote_code=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    adapter = LoraConfig(
        r=model["lora_rank"],
        lora_alpha=model["lora_alpha"],
        lora_dropout=model["lora_dropout"],
        target_modules="all-linear",
        modules_to_save=["score"],
        task_type="SEQ_CLS",
    )
    config = RewardConfig(
        output_dir=str(args.output_dir),
        model_init_kwargs={
            "revision": model["revision"],
            "trust_remote_code": True,
            "dtype": torch.bfloat16,
        },
        learning_rate=model["learning_rate"],
        num_train_epochs=model["epochs"],
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=model["global_pair_batch_size"],
        gradient_checkpointing=True,
        bf16=True,
        max_length=model["maximum_sequence_tokens_per_candidate"],
        center_rewards_coefficient=model["center_rewards_coefficient"],
        eval_strategy="epoch",
        save_strategy="epoch",
        logging_steps=5,
        seed=args.seed,
        data_seed=args.seed,
        report_to="none",
        remove_unused_columns=False,
    )
    trainer = RewardTrainer(
        model=model["base"],
        args=config,
        train_dataset=data["train"],
        eval_dataset=data["eval"],
        processing_class=tokenizer,
        peft_config=adapter,
        quantization_config=quantization,
    )
    train_result = trainer.train()
    trainer.save_model()
    tokenizer.save_pretrained(args.output_dir)
    run["status"] = "COMPLETE"
    run["training_metrics"] = train_result.metrics
    run["qualification_metrics"] = next(
        (entry for entry in reversed(trainer.state.log_history) if "eval_loss" in entry),
        None,
    )
    (args.output_dir / "run.json").write_text(json.dumps(run, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
