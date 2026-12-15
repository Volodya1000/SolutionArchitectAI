"""Check rendered view-instance identities without depending on visible labels."""

import xml.etree.ElementTree as ET  # nosec B405: declarations rejected before parsing

from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramEdge,
    DiagramManifest,
)


def svg_matches_manifest(data: bytes, manifest: DiagramManifest) -> bool:
    try:
        document: str = data.decode("utf-8", errors="strict")
        if "<!" in document.upper().replace("<!--", ""):
            return False
        root: ET.Element = ET.fromstring(document)  # nosec B314: declarations rejected above
    except (UnicodeDecodeError, ET.ParseError):
        return False
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        return False
    groups: dict[str, ET.Element] | None = _elements_by_id(root)
    if groups is None:
        return False
    return all(
        _is_group(groups.get(f"n_{node.instance_id.hex}"), "entity") for node in manifest.nodes
    ) and all(
        _matches_edge(groups.get(f"e_{edge.instance_id.hex}"), edge) for edge in manifest.edges
    )


def _elements_by_id(root: ET.Element) -> dict[str, ET.Element] | None:
    elements: dict[str, ET.Element] = {}
    element: ET.Element
    for element in root.iter():
        identifier: str = element.get("id", "")
        if not identifier:
            continue
        if identifier in elements:
            return None
        elements[identifier] = element
    return elements


def _matches_edge(group: ET.Element | None, edge: DiagramEdge) -> bool:
    return (
        group is not None
        and _is_group(group, "link")
        and group.get("data-entity-1") == f"n_{edge.source_node_id.hex}"
        and group.get("data-entity-2") == f"n_{edge.target_node_id.hex}"
    )


def _is_group(element: ET.Element | None, kind: str) -> bool:
    return (
        element is not None
        and element.tag == "{http://www.w3.org/2000/svg}g"
        and element.get("class") == kind
        and any(
            child.tag.rsplit("}", 1)[-1] in {"path", "line", "rect", "polygon", "ellipse", "circle"}
            for child in element.iter()
        )
    )
