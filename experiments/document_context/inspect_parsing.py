"""Measure parser structure and library chunkers without invoking an LLM."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from docling_core.transforms.chunker.hierarchical_chunker import HierarchicalChunker
from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer
from docling_core.types.doc.document import DoclingDocument
from pydantic import BaseModel, Field
from tiktoken import Encoding

from solution_architect_ai.domain.documents import ParsedDocument


class Structure(BaseModel):
    document: DoclingDocument | None = None


class Snapshot(BaseModel):
    source: str
    parsed: ParsedDocument
    parse_seconds: float
    max_rss_kib: int
    structure: Structure = Field(default_factory=Structure)


class GoldRequirement(BaseModel):
    id: str
    statement: str


class Gold(BaseModel):
    requirements: list[GoldRequirement]
    headings: list[str]


def main() -> None:
    cli: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plans", type=Path, required=True)
    cli.add_argument("--gold", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args: argparse.Namespace = cli.parse_args()
    gold: Gold = Gold.model_validate_json(args.gold.read_bytes())
    expected: Counter[str] = Counter(
        re.findall(r"\w+", "\n".join(item.statement for item in gold.requirements).casefold())
    )
    metrics: dict[str, object] = {}
    for path in sorted(args.plans.glob("*.json")):
        record: Snapshot = Snapshot.model_validate_json(path.read_bytes())
        observed: Counter[str] = Counter(re.findall(r"\w+", record.parsed.text.casefold()))
        item: dict[str, object] = {
            "parse_seconds": record.parse_seconds,
            "peak_rss_kib": record.max_rss_kib,
            "text_characters": len(record.parsed.text),
            "fragments": len(record.parsed.fragments),
            "gold_word_multiset_recall": sum((expected & observed).values()) / expected.total(),
            "requirement_markers": re.findall(r"R\d{2}", record.parsed.text),
        }
        document: DoclingDocument | None = record.structure.document
        if document is not None:
            chunk_counts: dict[str, int] = {
                "hierarchical": len(list(HierarchicalChunker().chunk(document)))
            }
            for budget in (128, 512, 4096):
                chunk_counts[f"hybrid_utf8_bytes_{budget}"] = len(
                    list(
                        HybridChunker(
                            tokenizer=OpenAITokenizer(
                                tokenizer=Encoding(
                                    name="byte-budget",
                                    pat_str=r"(?s).",
                                    mergeable_ranks={bytes([index]): index for index in range(256)},
                                    special_tokens={},
                                ),
                                max_tokens=budget,
                            )
                        ).chunk(document)
                    )
                )
            item["chunks"] = chunk_counts
            item["tables"] = [
                {
                    "rows": table.data.num_rows,
                    "columns": table.data.num_cols,
                    "cells": len(table.data.table_cells),
                    "column_headers": [
                        cell.text for cell in table.data.table_cells if cell.column_header
                    ],
                    "merged_cells": sum(
                        cell.col_span > 1 or cell.row_span > 1 for cell in table.data.table_cells
                    ),
                }
                for table in document.tables
            ]
        metrics[path.stem] = item
    args.output.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
