"""Conservative value normalization after exact graph citation validation."""

import re
from typing import Final

from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEvidence,
    SketchGraph,
    SketchNode,
)

_PORT_ONLY_SECURITY: Final[re.Pattern[str]] = re.compile(
    r"(?:(?:tcp|udp|ports?|порт|порта|порты|портов|порту)|[0-9]|[\s:=/#(),;.\-])+",
    re.IGNORECASE,
)
_PROTOCOL_FIELD: Final[re.Pattern[str]] = re.compile(
    r"(?P<name>[A-Za-z][A-Za-z0-9_.+\-]{0,39})(?P<ports>(?:\s*[/,:]\s*[0-9]{1,5})*)"
)
_PAIR_SEPARATOR: Final[str] = (
    r"(?:(?:\s|[|/:()=#\-])|(?:tcp|udp|ports?|порт|порта|порты|портов|порту))*"
)


def is_port_only_security(value: str) -> bool:
    if _PORT_ONLY_SECURITY.fullmatch(value) is None:
        return False
    numbers: list[str] = re.findall(r"[0-9]+", value)
    return bool(numbers) and all(0 < int(number) <= 65535 for number in numbers)


def canonicalize_transport(graph: SketchGraph) -> SketchGraph:
    """Use only cited spans on this edge/its endpoints, never another node or full source text."""
    nodes: dict[str, SketchNode] = {node.id: node for node in graph.nodes}
    edges: tuple[SketchEdge, ...] = tuple(_canonical_edge(edge, nodes) for edge in graph.edges)
    return SketchGraph(**{**graph.model_dump(), "edges": edges})


def _canonical_edge(edge: SketchEdge, nodes: dict[str, SketchNode]) -> SketchEdge:
    security: str = edge.security.strip()
    if "-" in security or not is_port_only_security(security):
        return edge
    ports: set[int] = {int(number) for number in re.findall(r"[0-9]+", security)}
    if len(ports) != 1:
        return edge
    port: int = next(iter(ports))
    protocol: str | None = _declared_protocol(edge.protocol, port)
    if protocol is None:
        return edge
    citations: tuple[SketchEvidence, ...] = (
        *edge.evidence,
        *nodes[edge.source].evidence,
        *nodes[edge.target].evidence,
    )
    if not any(_quote_has_pair(citation.quote, protocol, port) for citation in citations):
        return edge
    return SketchEdge(**{**edge.model_dump(), "protocol": f"{protocol}/{port}", "security": ""})


def _declared_protocol(value: str, port: int) -> str | None:
    match: re.Match[str] | None = _PROTOCOL_FIELD.fullmatch(value.strip())
    if match is None:
        return None
    declared_ports: set[int] = {int(number) for number in re.findall(r"[0-9]+", match["ports"])}
    if declared_ports and declared_ports != {port}:
        return None
    return match["name"]


def _quote_has_pair(quote: str, protocol: str, port: int) -> bool:
    # Local association avoids combining HTTPS/8443 with a different protocol's /443.
    pattern: str = (
        r"(?<![\w.+\-])"
        + re.escape(protocol)
        + r"(?![\w.+\-])"
        + _PAIR_SEPARATOR
        + r"(?P<port>[0-9]{1,5})(?![0-9])"
    )
    return any(int(match["port"]) == port for match in re.finditer(pattern, quote, re.IGNORECASE))
