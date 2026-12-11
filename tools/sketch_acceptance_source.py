"""Isolate the actual PDF inputs before any live sketch acceptance request."""

import json
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import uuid4

from pypdf import PdfReader, PdfWriter

INPUT_PAGES: Final[tuple[int, ...]] = (2, 3, 4, 5)
PART_III: Final[str] = "Часть III. Ожидаемый результат"


def prepare_input(source: Path, output: Path) -> None:
    """Copy only the four original input pages; never upload the original PDF."""
    reader: PdfReader = PdfReader(source)
    writer: PdfWriter = PdfWriter()
    text: str = "\n\n".join(reader.pages[number - 1].extract_text() for number in INPUT_PAGES)
    if "Часть I. Исходные требования" not in text or "Часть II." not in text:
        raise ValueError("The expected Parts I and II are absent from the selected PDF pages")
    if PART_III in text:
        raise ValueError("Expected-result content must not enter the live model input")
    number: int
    for number in INPUT_PAGES:
        writer.add_page(reader.pages[number - 1])
    output.mkdir(parents=True, exist_ok=False)
    input_pdf: Path = output / "input-parts-i-ii.pdf"
    writer.write(input_pdf)
    (output / "input-parts-i-ii.txt").write_text(text, encoding="utf-8")
    (output / "input-manifest.json").write_text(
        json.dumps(
            {
                "acceptance_id": str(uuid4()),
                "original_pdf": str(source),
                "original_pdf_sha256": sha256(source.read_bytes()).hexdigest(),
                "original_page_count": len(reader.pages),
                "selected_original_pages": INPUT_PAGES,
                "input_pdf_sha256": sha256(input_pdf.read_bytes()).hexdigest(),
                "input_text_sha256": sha256(text.encode()).hexdigest(),
                "input_pdf": input_pdf.name,
                "expected_result_used_for_generation": False,
                "fixture_or_catalogue_model_injected": False,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
