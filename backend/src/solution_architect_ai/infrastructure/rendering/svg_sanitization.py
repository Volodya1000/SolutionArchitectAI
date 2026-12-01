"""Pure UTF-8 SVG allowlist processing; no transport or PlantUML source handling."""

import re
import xml.etree.ElementTree as ET  # nosec B405: declarations rejected before parsing
from typing import Final

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure

_ELEMENTS: Final[frozenset[str]] = frozenset(
    {
        "svg",
        "g",
        "defs",
        "clipPath",
        "rect",
        "path",
        "polygon",
        "polyline",
        "line",
        "ellipse",
        "circle",
        "text",
        "tspan",
        "title",
        "desc",
    }
)
_ATTRIBUTES: Final[frozenset[str]] = frozenset(
    {
        "id",
        "class",
        "width",
        "height",
        "viewBox",
        "preserveAspectRatio",
        "version",
        "x",
        "y",
        "x1",
        "x2",
        "y1",
        "y2",
        "cx",
        "cy",
        "rx",
        "ry",
        "r",
        "d",
        "points",
        "fill",
        "stroke",
        "stroke-width",
        "stroke-dasharray",
        "stroke-linecap",
        "stroke-linejoin",
        "transform",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "textLength",
        "lengthAdjust",
        "text-anchor",
        "dominant-baseline",
        "opacity",
        "style",
    }
)


def sanitize_svg(data: bytes, *, provenance: str = "") -> str:
    try:
        document: str = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "Renderer вернул SVG не в UTF-8", status_code=503
        ) from None
    if "<!" in document.upper().replace("<!--", ""):
        # PlantUML emits comments; declarations and entity expansion are forbidden.
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "Renderer вернул небезопасный SVG", status_code=503
        )
    try:
        root: ET.Element = ET.fromstring(document)  # nosec B314: declarations rejected above
    except ET.ParseError:
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "Renderer вернул некорректный SVG", status_code=503
        ) from None
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "Renderer не вернул SVG", status_code=503
        )
    _sanitize_element(root, 0)
    if provenance:
        ET.SubElement(root, "{http://www.w3.org/2000/svg}desc").text = provenance
    return ET.tostring(root, encoding="unicode")


def _sanitize_element(element: ET.Element, depth: int) -> None:
    if depth > 64:
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "SVG превышает допустимую вложенность", status_code=503
        )
    child: ET.Element
    for child in list(element):
        local: str = child.tag.rsplit("}", 1)[-1]
        if local == "a":
            _sanitize_element(child, depth + 1)
            _unwrap_link(element, child)
        elif local not in _ELEMENTS or not child.tag.startswith("{http://www.w3.org/2000/svg}"):
            element.remove(child)
        else:
            _sanitize_element(child, depth + 1)
    _sanitize_attributes(element)


def _unwrap_link(parent: ET.Element, link: ET.Element) -> None:
    index: int = list(parent).index(link)
    parent.remove(link)
    descendant: ET.Element
    for descendant in reversed(list(link)):
        parent.insert(index, descendant)


def _sanitize_attributes(element: ET.Element) -> None:
    key: str
    value: str
    for key, value in list(element.attrib.items()):
        cleaned: str | None = _attribute_value(key, value)
        if cleaned is None:
            del element.attrib[key]
        else:
            element.attrib[key] = cleaned


def _attribute_value(key: str, value: str) -> str | None:
    if key not in _ATTRIBUTES:
        return None
    if key == "style":
        return _safe_style(value)
    if key in {"fill", "stroke"} and not re.fullmatch(_COLOR, value):
        return None
    return value


_COLOR: Final[str] = r"(?:#[0-9a-fA-F]{3,8}|none|transparent|black|white)"
_NUMBER: Final[str] = r"[0-9]+(?:\.[0-9]+)?(?:px|pt)?"
_STYLE_VALUES: Final[dict[str, str]] = {
    "stroke": _COLOR,
    "fill": _COLOR,
    "background": _COLOR,
    "stroke-width": _NUMBER,
    "stroke-dasharray": r"[0-9., ]+",
    "width": _NUMBER,
    "height": _NUMBER,
    "font-size": _NUMBER,
    "opacity": r"(?:0(?:\.[0-9]+)?|1(?:\.0+)?)",
    "stroke-linecap": r"(?:butt|round|square)",
    "stroke-linejoin": r"(?:miter|round|bevel)",
    "font-weight": r"(?:normal|bold|[1-9]00)",
    "font-style": r"(?:normal|italic|oblique)",
    "font-family": r"[a-zA-Z0-9 ,'-]+",
}


def _safe_style(style: str) -> str:
    declarations: list[str] = []
    declaration: str
    for declaration in style.split(";"):
        key: str
        value: str
        key, _, value = declaration.partition(":")
        key, value = key.strip().lower(), value.strip()
        pattern: str | None = _STYLE_VALUES.get(key)
        if pattern is not None and re.fullmatch(pattern, value):
            declarations.append(f"{key}:{value}")
    return ";".join(declarations)
