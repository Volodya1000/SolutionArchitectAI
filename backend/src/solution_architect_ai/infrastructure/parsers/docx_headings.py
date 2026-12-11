from typing import Final

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

# lxml's C extension exposes this type in its stubs, but not Pylint's static importer.
from lxml.etree import _Element  # pylint: disable=no-name-in-module

_HEADING_STYLE_IDS: Final[frozenset[str]] = frozenset(f"heading{number}" for number in range(1, 10))


def outline_level(element: _Element) -> int | None:
    outline: _Element | None = element.find(f"{qn('w:pPr')}/{qn('w:outlineLvl')}")
    value: str | None = None if outline is None else outline.get(qn("w:val"))
    return None if value is None else int(value)


def legacy_heading(element: _Element) -> bool:
    identifier: str = element.get(qn("w:styleId"), "")
    name: _Element | None = element.find(qn("w:name"))
    display_name: str = "" if name is None else name.get(qn("w:val"), "")
    return identifier.lower() in _HEADING_STYLE_IDS or display_name.startswith("Heading")


def inherited_heading(element: _Element) -> bool:
    parent: _Element | None = element.getparent()
    styles: tuple[_Element, ...] = () if parent is None else tuple(parent.findall(qn("w:style")))
    current: _Element | None = element
    visited: set[str] = set()
    fallback: bool = False
    while current is not None:
        identifier: str = current.get(qn("w:styleId"), "")
        if identifier in visited:
            break
        visited.add(identifier)
        level: int | None = outline_level(current)
        if level is not None:
            return 0 <= level < 9
        fallback = fallback or legacy_heading(current)
        based_on: _Element | None = current.find(qn("w:basedOn"))
        base_id: str | None = None if based_on is None else based_on.get(qn("w:val"))
        current = next((style for style in styles if style.get(qn("w:styleId")) == base_id), None)
    return fallback


def is_heading(paragraph: Paragraph, *, legacy: bool = False) -> bool:
    if legacy:
        # Historical pins reproduce the exact v1 display-name algorithm.
        return paragraph.style is not None and paragraph.style.name.startswith("Heading")
    # python-docx exposes outline properties only through the paragraph's OOXML element.
    level: int | None = outline_level(paragraph._p)  # pylint: disable=protected-access
    if level is not None:
        return 0 <= level < 9
    return paragraph.style is not None and inherited_heading(paragraph.style.element)
