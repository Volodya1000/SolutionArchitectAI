from io import BytesIO
from typing import cast
from uuid import uuid4, uuid5

import pytest
from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.styles.style import _ParagraphStyle
from docx.table import Table
from docx.text.paragraph import Paragraph

# lxml's C extension exposes this type in its stubs, but not Pylint's static importer.
from lxml.etree import _Element  # pylint: disable=no-name-in-module

from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.domain.documents import DOCX_PARSER_VERSION, LocatorKind, ParsedDocument
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.infrastructure.parsers.document_validator import DOCX_MIME


def parse(document: DocxDocument) -> ParsedDocument:
    output: BytesIO = BytesIO()
    document.save(output)
    return DocumentParser().parse(uuid4(), uuid4(), output.getvalue(), "source.docx", DOCX_MIME)


def set_outline(element: _Element, level: int | None) -> None:
    properties: _Element | None = element.find(qn("w:pPr"))
    if properties is None:
        properties = OxmlElement("w:pPr")
        element.insert(0, properties)
    outline: _Element | None = properties.find(qn("w:outlineLvl"))
    if outline is not None:
        properties.remove(outline)
    if level is not None:
        outline = OxmlElement("w:outlineLvl")
        outline.set(qn("w:val"), str(level))
        properties.append(outline)


def test_localized_outline_heading_keeps_its_source_section() -> None:
    document: DocxDocument = Document()
    document.add_heading("Раздел проверки доступа", level=1)
    document.add_paragraph("Каждый запрос проходит проверку.")
    style: _ParagraphStyle = cast(_ParagraphStyle, document.styles["Heading 1"])
    style.name = "Заголовок 1"
    assert style.element.pPr.outlineLvl.val == 0

    parsed: ParsedDocument = parse(document)

    assert [item.text for item in parsed.fragments] == [
        "Раздел проверки доступа",
        "Каждый запрос проходит проверку.",
    ]
    assert parsed.fragments[1].locator.section == "Раздел проверки доступа"


@pytest.mark.parametrize("level", range(9))
def test_direct_outline_levels_are_headings_without_a_heading_style(level: int) -> None:
    document: DocxDocument = Document()
    document.add_paragraph("Семантический раздел")
    # python-docx has no public paragraph outline-level setter.
    set_outline(document.element.body.p_lst[-1], level)
    document.add_paragraph("Условие раздела.")

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[1].locator.section == "Семантический раздел"


def test_heading_outline_is_inherited_through_localized_custom_styles() -> None:
    document: DocxDocument = Document()
    base: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Основной раздел", WD_STYLE_TYPE.PARAGRAPH)
    )
    set_outline(base.element, 1)
    child: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Локальный раздел", WD_STYLE_TYPE.PARAGRAPH)
    )
    child.base_style = base
    document.add_paragraph("Наследуемый раздел", style=child)
    document.add_paragraph("Условие после заголовка.")

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[1].locator.section == "Наследуемый раздел"


@pytest.mark.parametrize("direct", [True, False])
def test_explicit_body_outline_suppresses_inherited_and_legacy_headings(direct: bool) -> None:
    document: DocxDocument = Document()
    document.add_heading("Основной раздел", level=1)
    style: _ParagraphStyle = cast(_ParagraphStyle, document.styles["Heading 2"])
    document.add_paragraph("Обычный текст", style=style)
    # Exercise direct paragraph OOXML as well as the public style element.
    set_outline(document.element.body.p_lst[-1] if direct else style.element, 9)
    document.add_paragraph("Следующее условие.")

    parsed: ParsedDocument = parse(document)

    assert (
        parsed.fragments[1].locator.section
        == parsed.fragments[2].locator.section
        == "Основной раздел"
    )


def test_stable_builtin_style_identity_survives_localization_without_outline_metadata() -> None:
    document: DocxDocument = Document()
    document.add_heading("Раздел по идентичности стиля", level=2)
    style: _ParagraphStyle = cast(_ParagraphStyle, document.styles["Heading 2"])
    style.name = "Локализованный стиль"
    set_outline(style.element, None)
    document.add_paragraph("Связанное условие.")

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[1].locator.section == "Раздел по идентичности стиля"


def test_inherited_body_outline_overrides_legacy_heading_fallback() -> None:
    document: DocxDocument = Document()
    document.add_heading("Основной раздел", level=1)
    base: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Body Base", WD_STYLE_TYPE.PARAGRAPH)
    )
    set_outline(base.element, 9)
    child: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Heading Legacy", WD_STYLE_TYPE.PARAGRAPH)
    )
    child.base_style = base
    document.add_paragraph("Обычный текст", style=child)
    document.add_paragraph("Следующее условие.")

    parsed: ParsedDocument = parse(document)

    assert (
        parsed.fragments[1].locator.section
        == parsed.fragments[2].locator.section
        == "Основной раздел"
    )


def test_malformed_outline_level_is_a_typed_parse_failure() -> None:
    document: DocxDocument = Document()
    document.add_paragraph("Некорректный outline")
    # A malformed attribute cannot be authored with python-docx's validated setters.
    element: _Element = document.element.body.p_lst[-1]
    set_outline(element, 0)
    outline: _Element | None = element.find(f"{qn('w:pPr')}/{qn('w:outlineLvl')}")
    assert outline is not None
    outline.set(qn("w:val"), "invalid")

    with pytest.raises(DocumentFailure) as failure:
        parse(document)

    assert failure.value.code == DocumentErrorCode.PARSE_FAILED


def test_legacy_heading_display_name_remains_a_fallback_without_outline_metadata() -> None:
    document: DocxDocument = Document()
    style: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Heading Legacy", WD_STYLE_TYPE.PARAGRAPH)
    )
    document.add_paragraph("Исторический раздел", style=style)
    document.add_paragraph("Старое условие.")

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[1].locator.section == "Исторический раздел"


def test_a_localized_style_name_without_outline_is_not_a_language_heuristic() -> None:
    document: DocxDocument = Document()
    document.add_heading("Основной раздел", level=1)
    style: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Заголовок заметки", WD_STYLE_TYPE.PARAGRAPH)
    )
    document.add_paragraph("Обычная заметка", style=style)
    document.add_paragraph("Следующее условие.")

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[2].locator.section == "Основной раздел"


def test_style_inheritance_cycle_terminates_without_inventing_a_heading() -> None:
    document: DocxDocument = Document()
    first: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Первый стиль", WD_STYLE_TYPE.PARAGRAPH)
    )
    second: _ParagraphStyle = cast(
        _ParagraphStyle, document.styles.add_style("Второй стиль", WD_STYLE_TYPE.PARAGRAPH)
    )
    first.base_style = second
    second.base_style = first
    document.add_paragraph("Циклическое наследование стилей", style=first)

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[0].text == "Циклическое наследование стилей"
    assert parsed.fragments[0].locator.section == ""


def test_localized_heading_in_a_table_keeps_cell_location_and_does_not_escape_scope() -> None:
    document: DocxDocument = Document()
    document.add_heading("Внешний раздел", level=1)
    table: Table = document.add_table(rows=1, cols=1)
    heading: Paragraph = table.cell(0, 0).paragraphs[0]
    heading.text = "Раздел ячейки"
    heading.style = document.styles["Heading 2"]
    style: _ParagraphStyle = cast(_ParagraphStyle, document.styles["Heading 2"])
    style.name = "Заголовок ячейки"
    table.cell(0, 0).add_paragraph("Условие внутри ячейки.")
    document.add_paragraph("Условие снаружи таблицы.")

    parsed: ParsedDocument = parse(document)

    assert parsed.fragments[2].text == "Условие внутри ячейки."
    assert parsed.fragments[2].locator.kind == LocatorKind.TABLE_CELL
    assert parsed.fragments[2].locator.path == "body/block/2/row/1/cell/1/block/2"
    assert parsed.fragments[2].locator.section == "Раздел ячейки"
    assert parsed.fragments[3].locator.section == "Внешний раздел"
    assert parsed.parser_version == DOCX_PARSER_VERSION == "documents-docx-v2"
    assert parsed.fragments[2].fragment_id == uuid5(
        parsed.version_id,
        "documents-docx-v2/table_cell/2/2/body/block/2/row/1/cell/1/block/2",
    )
