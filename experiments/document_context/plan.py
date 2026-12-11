"""Run with PYTHONPATH pointing at the frozen backend revision being compared."""

import argparse
import json
import resource
import sys
import time
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Final
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.context.context_models import (
    ContextPack,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import render_messages
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser

MIMES: Final[dict[str, str]] = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
NAMESPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000099")


def docling_parse(path: Path, version_id: UUID) -> tuple[ParsedDocument, dict[str, object]]:
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling_core.transforms.chunker.hierarchical_chunker import HierarchicalChunker
    from docling_core.types.doc.document import DoclingDocument
    from docling_core.types.doc.items.table.table import TableItem
    from docling_core.types.doc.items.text import SectionHeaderItem, TextItem

    filename: str = path.name.removesuffix(".source")
    options: PdfPipelineOptions = PdfPipelineOptions(
        do_ocr=False,
        do_table_structure=True,
        document_timeout=120,
        enable_remote_services=False,
        allow_external_plugins=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=2),
    )
    converter: DocumentConverter = DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX, InputFormat.MD],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    document: DoclingDocument
    if path.suffix == ".txt":
        from docling_core.types.doc.labels import DocItemLabel

        document = DoclingDocument(name=filename)
        for line in path.read_text().splitlines():
            if line.strip():
                document.add_text(label=DocItemLabel.TEXT, text=line, orig=line)
    else:
        document = converter.convert(
            DocumentStream(name=filename, stream=BytesIO(path.read_bytes())),
            max_num_pages=500,
            max_file_size=20 * 1024 * 1024,
        ).document
    fragments: list[DocumentFragment] = []
    headings: dict[int, str] = {}
    for item, _level in document.iterate_items():
        if isinstance(item, SectionHeaderItem):
            headings = {key: value for key, value in headings.items() if key < item.level}
            headings[item.level] = item.text
        section: str = " / ".join(headings.values())
        if isinstance(item, TextItem) and item.orig.strip():
            page: int = item.prov[0].page_no if item.prov else len(fragments) + 1
            fragments.append(
                DocumentFragment(
                    uuid5(version_id, item.self_ref),
                    item.orig,
                    SourceLocator(
                        LocatorKind.PAGE if item.prov else LocatorKind.PARAGRAPH,
                        page,
                        page,
                        section,
                        item.self_ref,
                    ),
                )
            )
        elif isinstance(item, TableItem):
            header: str = " | ".join(
                cell.text for cell in item.data.table_cells if cell.column_header
            )
            for index, cell in enumerate(item.data.table_cells):
                if not cell.text.strip():
                    continue
                reference: str = f"{item.self_ref}/row/{cell.start_row_offset_idx}/cell/{cell.start_col_offset_idx}"
                fragments.append(
                    DocumentFragment(
                        uuid5(version_id, reference),
                        cell.text,
                        SourceLocator(
                            LocatorKind.TABLE_CELL,
                            index + 1,
                            index + 1,
                            section + " | " + header,
                            reference,
                        ),
                    )
                )
    chunks: list[dict[str, object]] = [
        chunk.model_dump(mode="json") for chunk in HierarchicalChunker().chunk(document)
    ]
    result: ParsedDocument = ParsedDocument(
        uuid5(NAMESPACE, filename),
        version_id,
        sha256(path.read_bytes()).hexdigest(),
        "docling-2.158.0-core-2.110.0",
        "\n".join(fragment.text for fragment in fragments),
        tuple(fragments),
    )
    return result, {
        "hierarchical_chunks": len(chunks),
        "chunks": chunks,
        "headings": [item.text for item in document.texts if isinstance(item, SectionHeaderItem)],
        "tables": [item.model_dump(mode="json") for item in document.tables],
        "document": document.model_dump(mode="json"),
    }


def main() -> None:
    cli: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--parser", choices=["native", "docling"], required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--windows", nargs="+", type=int, default=[12288])
    cli.add_argument("--output-limit", type=int)
    cli.add_argument("--shared-grid", action="store_true")
    args: argparse.Namespace = cli.parse_args()
    source: Path = args.source
    filename: str = source.name.removesuffix(".source")
    version_id: UUID = uuid5(NAMESPACE, filename)
    start: float = time.perf_counter()
    parsed: ParsedDocument
    structural: dict[str, object] = {}
    if args.parser == "docling":
        parsed, structural = docling_parse(source, version_id)
    else:
        parsed = DocumentParser().parse(
            uuid5(NAMESPACE, filename),
            version_id,
            source.read_bytes(),
            filename,
            MIMES[Path(filename).suffix],
        )
    parse_seconds: float = time.perf_counter() - start
    plans: list[dict[str, object]] = []
    for window in args.windows:
        # Larger arms use separate provider input/output capabilities. In the historical
        # builder a synthetic total of input + output emulates independent limits exactly.
        output_limit: int = args.output_limit or (6912 if window == 12288 else 65536)
        total: int = window if window == 12288 or args.shared_grid else window + output_limit
        policy: ContextPolicy = ContextPolicy(total, output_limit, 256, StructuredMode.JSON_TEXT, 2)
        builder: ExtractionContextBuilder = ExtractionContextBuilder(
            LangChainTokenCounter(2, chat_prompt=False), policy
        )
        pack: ContextPack = builder.build(
            (parsed,), "Extract every explicit requirement; preserve conditions and exceptions."
        )
        profile: ModelProfile = ModelProfile(
            "gemini-3.1-flash-lite", StructuredMode.JSON_TEXT, total, output_limit, 256
        )
        requests: list[dict[str, object]] = []
        for part in pack.parts:
            messages: tuple[StructuredMessage, ...] = render_messages(
                StructuredRequest(part.messages, profile), RequirementsExtraction
            )
            requests.append(
                {
                    "id": part.id,
                    "fragments": [asdict(item) for item in part.fragments],
                    "primary_fragment_ids": sorted(part.primary_fragment_ids)
                    if part.primary_fragment_ids
                    else None,
                    "messages": [
                        {"role": item.role.value, "content": item.content} for item in messages
                    ],
                    "estimate": part.token_estimate,
                    "output_limit": output_limit,
                }
            )
        plans.append({"window": window, "context_digest": pack.digest, "requests": requests})
    payload: dict[str, object] = {
        "source": filename,
        "sha256": parsed.sha256,
        "parser": args.parser,
        "parse_seconds": parse_seconds,
        "max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "parsed": asdict(parsed),
        "structure": structural,
        "schema": RequirementsExtraction.model_json_schema(),
        "plans": plans,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, default=str, indent=2) + "\n")
    sys.stdout.write(str((source.name, args.parser, parse_seconds)) + "\n")


if __name__ == "__main__":
    main()
