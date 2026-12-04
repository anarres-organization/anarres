#!/usr/bin/env python3
"""Build task-specific JudgmentBench context with pinned dense retrieval."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path


DEFAULT_MODEL = "Qwen/Qwen3-Embedding-0.6B"


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_pdf(path: Path, pdftotext: str, pdftoppm: str, tesseract: str) -> tuple[str, str]:
    extracted = subprocess.run(
        [pdftotext, "-layout", str(path), "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if len(extracted) >= 200:
        return extracted, "embedded_text"

    with tempfile.TemporaryDirectory(prefix="judgmentbench-ocr-") as directory:
        prefix = Path(directory) / "page"
        subprocess.run(
            [pdftoppm, "-jpeg", "-r", "200", str(path), str(prefix)],
            check=True,
            capture_output=True,
        )
        pages = []
        for image in sorted(Path(directory).glob("page-*.jpg")):
            page = subprocess.run(
                [tesseract, str(image), "stdout"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            if page:
                pages.append(page)
        return "\n\n".join(pages), "ocr"


def token_chunks(text: str, tokenizer, size: int, overlap: int) -> list[str]:
    token_ids = tokenizer.encode(text, add_special_tokens=False)
    step = size - overlap
    return [
        tokenizer.decode(token_ids[start : start + size], skip_special_tokens=True).strip()
        for start in range(0, len(token_ids), step)
        if token_ids[start : start + size]
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--extracted-text-root",
        type=Path,
        help="Optional directory of <document_id>.txt files prepared from the pinned PDFs.",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--chunk-tokens", type=int, default=512)
    parser.add_argument("--chunk-overlap", type=int, default=128)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--pdftotext", default="pdftotext")
    parser.add_argument("--pdftoppm", default="pdftoppm")
    parser.add_argument("--tesseract", default="tesseract")
    args = parser.parse_args()

    if args.chunk_overlap >= args.chunk_tokens:
        raise ValueError("chunk overlap must be smaller than chunk size")

    from sentence_transformers import SentenceTransformer

    tasks_path = args.dataset_root / "base" / "tasks.csv"
    documents_path = args.dataset_root / "base" / "documents.csv"
    tasks = {row["task_id"]: row for row in rows(tasks_path)}
    documents: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows(documents_path):
        documents[row["task_id"]].append(row)

    model = SentenceTransformer(args.model, device=args.device)
    tokenizer = model.tokenizer
    task_context = {}
    for task_id, task in sorted(tasks.items()):
        chunks = []
        extraction = []
        for document in sorted(documents[task_id], key=lambda row: int(row["document_order"])):
            path = args.dataset_root / document["file_path"]
            if sha256(path) != document["sha256"]:
                raise ValueError(f"document hash mismatch: {path}")
            prepared = (
                args.extracted_text_root / f"{document['document_id']}.txt"
                if args.extracted_text_root
                else None
            )
            if prepared is not None:
                text, method = prepared.read_text(), "prepared_text"
            else:
                text, method = extract_pdf(path, args.pdftotext, args.pdftoppm, args.tesseract)
            extraction.append(
                {
                    "document_id": document["document_id"],
                    "file_sha256": document["sha256"],
                    "method": method,
                }
            )
            for index, chunk in enumerate(
                token_chunks(text, tokenizer, args.chunk_tokens, args.chunk_overlap)
            ):
                chunks.append(
                    {
                        "document_id": document["document_id"],
                        "chunk_index": index,
                        "text": chunk,
                    }
                )

        selected = []
        if chunks:
            passages = [row["text"] for row in chunks]
            passage_embeddings = model.encode(
                passages,
                batch_size=16,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            query_embedding = model.encode(
                [task["prompt"]],
                prompt_name="query",
                normalize_embeddings=True,
                show_progress_bar=False,
            )[0]
            scores = passage_embeddings @ query_embedding
            order = sorted(range(len(chunks)), key=lambda index: (-float(scores[index]), index))
            for rank, index in enumerate(order[: args.top_k], 1):
                selected.append({**chunks[index], "rank": rank, "score": float(scores[index])})

        task_context[task_id] = {
            "documents": extraction,
            "retrieved_chunks": selected,
            "retrieved_text": "\n\n".join(
                f"[Document {row['document_id']}, chunk {row['chunk_index']}]\n{row['text']}"
                for row in selected
            ),
        }

    result = {
        "artifact": "JUDGMENTBENCH_RETRIEVED_CONTEXT_V1",
        "method": {
            "embedding_model": args.model,
            "chunk_tokens": args.chunk_tokens,
            "chunk_overlap": args.chunk_overlap,
            "top_k": args.top_k,
            "query": "task prompt",
            "note": (
                "The paper specifies Qwen-3 embeddings and top-10 retrieval but does not report "
                "chunk size or overlap. Those implementation choices are pinned here."
            ),
        },
        "input_sha256": {
            "tasks": sha256(tasks_path),
            "documents": sha256(documents_path),
        },
        "tasks": task_context,
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
