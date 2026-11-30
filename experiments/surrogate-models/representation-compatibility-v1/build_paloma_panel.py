#!/usr/bin/env python3
"""Build the frozen text panel without committing benchmark content."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path


def selection_digest(seed: int, source: str, example_id: str) -> str:
    value = f"{seed}\0{source}\0{example_id}".encode()
    return hashlib.sha256(value).hexdigest()


def select_examples(
    examples: Iterable[dict[str, str]], *, source: str, seed: int, count: int
) -> list[dict[str, str]]:
    ranked = sorted(examples, key=lambda row: selection_digest(seed, source, row["example_id"]))
    if len(ranked) < count:
        raise ValueError(f"{source} contains {len(ranked)} examples; {count} are required")
    return ranked[:count]


def read_examples(root: Path, source: str, split: str) -> list[dict[str, str]]:
    examples: list[dict[str, str]] = []
    paths = sorted((root / source / split).glob("*.jsonl.gz"))
    if not paths:
        raise FileNotFoundError(f"no {split} shards found for {source}")
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream):
                row = json.loads(line)
                text = row.get("text")
                if not isinstance(text, str) or not text.strip():
                    continue
                relative = path.relative_to(root).as_posix()
                text_digest = hashlib.sha256(text.encode()).hexdigest()
                examples.append(
                    {
                        "example_id": f"{relative}:{line_number}:{text_digest}",
                        "text": text,
                    }
                )
    return examples


def build(
    protocol_path: Path, dataset_root: Path, output_path: Path, receipt_path: Path
) -> dict[str, object]:
    protocol = json.loads(protocol_path.read_text())
    dataset = protocol["dataset"]
    count = int(dataset["documents_per_source_per_partition"])
    seeds = dataset["partition_seeds"]
    panel: list[dict[str, str]] = []
    for source in dataset["sources"]:
        fit = select_examples(
            read_examples(dataset_root, source, dataset["fit_split"]),
            source=source,
            seed=seeds["fit"],
            count=count,
        )
        test = read_examples(dataset_root, source, dataset["heldout_split"])
        selected = {
            "layer_selection": select_examples(
                test, source=source, seed=seeds["layer_selection"], count=count
            ),
            "score": select_examples(test, source=source, seed=seeds["score"], count=count),
        }
        fit_ids = {row["example_id"] for row in fit}
        if any(row["example_id"] in fit_ids for rows in selected.values() for row in rows):
            raise ValueError("fit and held-out partitions overlap")
        layer_ids = {row["example_id"] for row in selected["layer_selection"]}
        score_ids = {row["example_id"] for row in selected["score"]}
        overlap = layer_ids & score_ids
        if overlap:
            # Re-rank the remaining test examples for the score partition.
            remaining = (row for row in test if row["example_id"] not in layer_ids)
            selected["score"] = select_examples(
                remaining, source=source, seed=seeds["score"], count=count
            )
        for partition, rows in (("fit", fit), *selected.items()):
            for row in rows:
                panel.append({"partition": partition, "source_id": source, **row})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as stream:
        for row in panel:
            stream.write(json.dumps(row, sort_keys=True) + "\n")
    panel_sha256 = hashlib.sha256(output_path.read_bytes()).hexdigest()
    receipt: dict[str, object] = {
        "artifact": "anarres_representation_panel_receipt_v1",
        "dataset_repository": dataset["repository"],
        "dataset_revision": dataset["revision"],
        "examples": len(panel),
        "sources": len(dataset["sources"]),
        "examples_per_source_per_partition": count,
        "panel_sha256": panel_sha256,
        "raw_text_released": False,
    }
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=Path(__file__).with_name("PROTOCOL.json"))
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    build(args.protocol, args.dataset_root, args.output, args.receipt)


if __name__ == "__main__":
    main()
