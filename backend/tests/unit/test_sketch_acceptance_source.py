from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from tools.sketch_acceptance_source import PART_III, prepare_input


def test_live_acceptance_uses_only_actual_pdf_input_pages(tmp_path: Path) -> None:
    source: Path = Path(__file__).resolve().parents[3] / "docs" / "pdf" / "example.pdf"
    output: Path = tmp_path / "acceptance"

    prepare_input(source, output)

    prepared: PdfReader = PdfReader(output / "input-parts-i-ii.pdf")
    original: PdfReader = PdfReader(source)
    assert len(prepared.pages) == 4
    assert [page.extract_text() for page in prepared.pages] == [
        page.extract_text() for page in original.pages[1:5]
    ]
    text: str = (output / "input-parts-i-ii.txt").read_text(encoding="utf-8")
    assert "R-01" in text
    assert "ARCH-02" in text
    assert PART_III not in text


def test_input_preparation_refuses_reusing_existing_evidence(tmp_path: Path) -> None:
    source: Path = Path(__file__).resolve().parents[3] / "docs" / "pdf" / "example.pdf"

    with pytest.raises(FileExistsError):
        prepare_input(source, tmp_path)


def test_input_preparation_rejects_changed_page_boundaries(tmp_path: Path) -> None:
    source: Path = tmp_path / "changed.pdf"
    writer: PdfWriter = PdfWriter()
    for _ in range(5):
        writer.add_blank_page(width=100, height=100)
    writer.write(source)

    with pytest.raises(ValueError, match="Parts I and II are absent"):
        prepare_input(source, tmp_path / "acceptance")
