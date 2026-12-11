"""Generate public synthetic fixtures once; comparisons use their frozen SHA-256 hashes."""

import json
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Final, cast
from xml.sax.saxutils import escape

from docx import Document
from docx.document import Document as WordDocument
from docx.table import Table as WordTable
from docx.table import _Cell, _Row
from pydantic import BaseModel
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT: Final[Path] = Path(__file__).parent / "corpus"


class CorpusSpec(BaseModel):
    statements: tuple[str, ...]
    headings: tuple[str, ...]
    background: str
    scope: str


SPEC: Final[CorpusSpec] = CorpusSpec.model_validate_json((ROOT / "spec.json").read_bytes())
STATEMENTS: Final[tuple[str, ...]] = SPEC.statements
HEADINGS: Final[tuple[str, ...]] = SPEC.headings
BACKGROUND: Final[str] = SPEC.background


def generate() -> None:
    ROOT.mkdir(exist_ok=True)
    lines: list[str] = ["# Contract / Контракт"]
    word: WordDocument = Document()
    word.add_heading("Contract / Контракт", 0)
    pdfmetrics.registerFont(
        TTFont("FixtureSans", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    )
    style: ParagraphStyle = ParagraphStyle(
        "fixture", fontName="FixtureSans", fontSize=10, leading=14
    )
    story: list[Flowable] = [Paragraph("Contract / Контракт", style)]
    for section, heading in enumerate(HEADINGS):
        lines.extend(["", "## " + heading, BACKGROUND, ""])
        word.add_heading(heading, 1 if section in (0, 2) else 2)
        word.add_paragraph(BACKGROUND)
        story.extend(
            [Spacer(1, 12), Paragraph(escape(heading), style), Paragraph(BACKGROUND, style)]
        )
        if section == 2:
            rows: list[list[str]] = [
                ["Field contract / Правила полей", "", ""],
                ["ID", "Rule / Правило", "Scope"],
            ]
            word_table: WordTable = word.add_table(rows=2, cols=3)
            word_table.cell(0, 0).merge(word_table.cell(0, 2)).text = rows[0][0]
            for column, value in enumerate(rows[1]):
                word_table.cell(1, column).text = value
            for index in range(8, 12):
                identifier, _, rule = STATEMENTS[index].partition(" ")
                rows.append([identifier, rule, SPEC.scope])
                append_row: Callable[[], _Row] = cast(Callable[[], _Row], word_table.add_row)
                cells: tuple[_Cell, ...] = append_row().cells
                for column, value in enumerate(rows[-1]):
                    cells[column].text = value
            table: Table = Table(
                [[Paragraph(escape(cell), style) for cell in row] for row in rows],
                colWidths=[34, 230, 90],
                repeatRows=2,
            )
            table.setStyle(
                TableStyle(
                    [
                        ("SPAN", (0, 0), (2, 0)),
                        ("GRID", (0, 0), (-1, -1), 0.5, "black"),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(table)
            lines.extend(["| ID | Rule / Правило | Scope |", "| --- | --- | --- |"])
            lines.extend("| " + " | ".join(row) + " |" for row in rows[2:])
        else:
            for statement in STATEMENTS[section * 4 : section * 4 + 4]:
                lines.extend([statement, ""])
                word.add_paragraph(statement)
                story.extend(
                    [Paragraph(escape(statement).replace("\n", "<br/>"), style), Spacer(1, 8)]
                )
    markdown: str = "\n".join(lines) + "\n"
    (ROOT / "contract.md.source").write_text(markdown, encoding="utf-8")
    (ROOT / "contract.txt").write_text(markdown, encoding="utf-8")
    word.save(str(ROOT / "contract.docx"))
    SimpleDocTemplate(
        str(ROOT / "contract.pdf"),
        pagesize=(420, 595),
        leftMargin=30,
        rightMargin=30,
        topMargin=30,
        bottomMargin=30,
    ).build(story)
    gold: dict[str, object] = {
        "annotation_status": "provisional_agent_authored_synthetic",
        "requirements": [
            {"id": statement[:3], "statement": statement[4:]} for statement in STATEMENTS
        ],
        "headings": list(HEADINGS),
        "table_rows": 6,
        "table_columns": 3,
        "sources": {
            path.name.removesuffix(".source"): sha256(path.read_bytes()).hexdigest()
            for path in sorted(ROOT.glob("contract.*"))
        },
    }
    (ROOT / "gold.json").write_text(
        json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    generate()
