#!/usr/bin/env python3
"""Score one JudgmentBench reward model on labeled development tasks."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

BOOTSTRAP_SEED = 20261208


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def set_padding_token(model: object, pad_token_id: int) -> None:
    """Set padding on both ordinary and composite model configurations."""
    model.config.pad_token_id = pad_token_id
    get_text_config = getattr(model.config, "get_text_config", None)
    text_config = (
        get_text_config()
        if get_text_config is not None
        else getattr(model.config, "text_config", None)
    )
    if text_config is not None:
        text_config.pad_token_id = pad_token_id


def reward_text(prompt: str, response: str, eos_token: str) -> str:
    """Match TRL's non-conversational reward-model preprocessing."""
    if not response.endswith(eos_token):
        response += eos_token
    return prompt + response


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    index = round((len(ordered) - 1) * probability)
    return ordered[index]


def task_bootstrap_interval(
    values: list[tuple[str, float]], *, samples: int = 10_000
) -> list[float]:
    by_task: dict[str, list[float]] = defaultdict(list)
    for task_id, value in values:
        by_task[task_id].append(value)
    tasks = sorted(by_task)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates = []
    for _ in range(samples):
        sampled = [rng.choice(tasks) for _ in tasks]
        outcomes = [value for task_id in sampled for value in by_task[task_id]]
        estimates.append(sum(outcomes) / len(outcomes))
    return [percentile(estimates, 0.025), percentile(estimates, 0.975)]


def summarize(values: list[tuple[str, float]]) -> dict[str, float | int | list[float]]:
    return {
        "comparisons": len(values),
        "rate": sum(value for _, value in values) / len(values),
        "task_bootstrap_95_interval": task_bootstrap_interval(values),
    }


def cohen_kappa(labels: list[tuple[str, str]]) -> float:
    observed = sum(left == right for left, right in labels) / len(labels)
    categories = sorted({value for pair in labels for value in pair})
    expected = sum(
        (sum(left == category for left, _ in labels) / len(labels))
        * (sum(right == category for _, right in labels) / len(labels))
        for category in categories
    )
    return 1.0 if expected == 1.0 and observed == 1.0 else (observed - expected) / (1 - expected)


def task_bootstrap_kappa(
    values: list[tuple[str, str, str]], *, samples: int = 10_000
) -> dict[str, float | list[float]]:
    by_task: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for task_id, human_label, model_label in values:
        by_task[task_id].append((human_label, model_label))
    tasks = sorted(by_task)
    rng = random.Random(BOOTSTRAP_SEED)
    estimates = []
    for _ in range(samples):
        sampled = [rng.choice(tasks) for _ in tasks]
        labels = [pair for task_id in sampled for pair in by_task[task_id]]
        estimates.append(cohen_kappa(labels))
    labels = [(human_label, model_label) for _, human_label, model_label in values]
    return {
        "cohen_kappa": cohen_kappa(labels),
        "task_bootstrap_95_interval": [
            percentile(estimates, 0.025),
            percentile(estimates, 0.975),
        ],
    }


def quality_contrast(annotation: dict[str, str]) -> str:
    values = sorted(
        (
            (int(annotation["option_a_quality_level_order"]), annotation["option_a_quality_level"]),
            (int(annotation["option_b_quality_level_order"]), annotation["option_b_quality_level"]),
        )
    )
    return "_".join(value for _, value in values)


def summarize_scores(scored: list[dict], annotations: dict[str, dict[str, str]]) -> dict:
    agreement = []
    labels = []
    longer = []
    by_contrast: dict[str, list[tuple[str, float]]] = defaultdict(list)
    ties = 0
    for item in scored:
        annotation = annotations[item["annotation_id"]]
        if item["chosen_reward"] == item["rejected_reward"]:
            selected = None
            model_option = "TIE"
            agreement_value = 0.5
            ties += 1
        elif item["chosen_reward"] > item["rejected_reward"]:
            selected = item["chosen_output_id"]
            model_option = "A" if selected == annotation["option_a_output_id"] else "B"
            agreement_value = 1.0
        else:
            selected = item["rejected_output_id"]
            model_option = "A" if selected == annotation["option_a_output_id"] else "B"
            agreement_value = 0.0
        task_id = item["task_id"]
        agreement.append((task_id, agreement_value))
        labels.append((task_id, annotation["preferred_option"], model_option))
        contrast = quality_contrast(annotation)
        by_contrast[contrast].append((task_id, agreement_value))
        if selected is not None:
            selected_words = item[
                "chosen_words" if selected == item["chosen_output_id"] else "rejected_words"
            ]
            other_words = item[
                "rejected_words" if selected == item["chosen_output_id"] else "chosen_words"
            ]
            longer.append((task_id, float(selected_words > other_words)))
    return {
        "attorney_agreement": summarize(agreement),
        "chance_corrected_attorney_agreement": task_bootstrap_kappa(labels),
        "attorney_agreement_by_quality_contrast": {
            key: summarize(value) for key, value in sorted(by_contrast.items())
        },
        "longer_output_selected": summarize(longer) if longer else None,
        "exact_reward_ties": ties,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    protocol = json.loads(args.protocol.read_text())
    model_config = protocol["model"]
    data = jsonl(args.data)
    annotations = {row["annotation_id"]: row for row in rows(args.annotations)}
    if missing := {row["annotation_id"] for row in data} - set(annotations):
        raise ValueError(f"annotations missing {len(missing)} comparison IDs")

    run = {
        "artifact": "JUDGMENTBENCH_REWARD_MODEL_SCORE_V1",
        "status": "DRY_RUN" if not args.execute else "STARTED",
        "base_model": model_config["base"],
        "base_model_revision": model_config["revision"],
        "adapter": str(args.adapter) if args.adapter else None,
        "counts": {
            "comparisons": len(data),
            "tasks": len({row["task_id"] for row in data}),
        },
        "input_sha256": {
            "protocol": sha256(args.protocol),
            "data": sha256(args.data),
            "annotations": sha256(args.annotations),
        },
    }
    if not args.execute:
        print(json.dumps(run, indent=2, sort_keys=True))
        return

    import torch
    from peft import PeftModel
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, BitsAndBytesConfig

    torch.manual_seed(BOOTSTRAP_SEED)
    tokenizer = AutoTokenizer.from_pretrained(
        model_config["base"],
        revision=model_config["revision"],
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
    model = AutoModelForSequenceClassification.from_pretrained(
        model_config["base"],
        revision=model_config["revision"],
        num_labels=1,
        trust_remote_code=True,
        dtype=torch.bfloat16,
        quantization_config=quantization,
        device_map="auto",
    )
    if args.adapter:
        model = PeftModel.from_pretrained(model, args.adapter)
    set_padding_token(model, tokenizer.pad_token_id)
    model.eval()

    candidates = []
    for row in data:
        for side in ("chosen", "rejected"):
            candidates.append(
                (row, side, reward_text(row["prompt"], row[side], tokenizer.eos_token))
            )
    rewards = []
    for start in range(0, len(candidates), args.batch_size):
        batch = candidates[start : start + args.batch_size]
        encoded = tokenizer(
            [text for _, _, text in batch],
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=model_config["maximum_sequence_tokens_per_candidate"],
        ).to(model.device)
        with torch.inference_mode():
            values = model(**encoded).logits.squeeze(-1).float().cpu().tolist()
        if not isinstance(values, list):
            values = [values]
        rewards.extend(float(value) for value in values)

    scored = []
    for index, row in enumerate(data):
        scored.append(
            {
                "annotation_id": row["annotation_id"],
                "task_id": row["task_id"],
                "chosen_output_id": row["chosen_output_id"],
                "rejected_output_id": row["rejected_output_id"],
                "chosen_reward": rewards[2 * index],
                "rejected_reward": rewards[2 * index + 1],
                "chosen_words": len(row["chosen"].split()),
                "rejected_words": len(row["rejected"].split()),
            }
        )
    run["status"] = "COMPLETE"
    run["metrics"] = summarize_scores(scored, annotations)
    run["scores"] = scored
    args.output.write_text(json.dumps(run, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
