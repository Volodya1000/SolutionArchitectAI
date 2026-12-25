from typing import Final

import pytest

from backend.test_helpers.sketches import sketch_graph
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchGraph,
    SketchKind,
)
from solution_architect_ai.infrastructure.rendering.sketch_diagram_generator import project_sketch

PURPOSE: Final[str] = "Обеспечить доступ к актуальной структуре подразделений для обработки продаж"
CONDITION: Final[str] = "Справочник должен быть полностью готов до начала обработки продаж"


def projection_graph(
    *,
    data: str = "Полный справочник подразделений",
    purpose: str = PURPOSE,
    condition: str = CONDITION,
    security: str = "TLS",
) -> SketchGraph:
    graph: SketchGraph = sketch_graph(SketchKind.DATA_FLOW)
    original: SketchEdge = graph.edges[0]
    edge: SketchEdge = SketchEdge(
        id=original.id,
        source=original.source,
        target=original.target,
        kind=original.kind,
        evidence=original.evidence,
        label="Передача полного справочника подразделений",
        data=data,
        purpose=purpose,
        frequency="Ежедневно 06:00-06:15",
        protocol="HTTPS",
        security=security,
        condition=condition,
    )
    return SketchGraph(
        kind=graph.kind,
        title=graph.title,
        nodes=graph.nodes,
        edges=(edge,),
        sources=graph.sources,
        notes=graph.notes,
    )


def test_projection_keeps_arrow_compact_and_separates_the_documented_condition() -> None:
    graph: SketchGraph = projection_graph()
    original: str = graph.model_dump_json()
    puml: str = project_sketch(graph)
    arrow: str = next(line for line in puml.splitlines() if " -[#" in line)
    assert arrow.endswith(r"Полный справочник подразделений\nHTTPS <U+00B7> TLS")
    assert PURPOSE not in arrow
    assert CONDITION not in arrow
    assert r"Ежедневно" not in arrow
    assert "skinparam legendBackgroundColor #E4F6ED" in puml
    assert "legend bottom\n**Условия**" in puml
    legend_text: str = (
        puml.replace("<color:#234E3B>", "").replace("</color>", "").replace("\n", " ")
    )
    assert (
        "Связь<U+003A> Передача полного справочника подразделений <U+00B7> Source A <U+2192> Target B"
        in legend_text
    )
    assert (
        "Условие<U+003A> Справочник должен быть полностью готов до начала обработки продаж"
        in legend_text
    )
    assert f"' edge records purpose: {PURPOSE}" in puml
    assert "' edge records data: Полный справочник подразделений" in puml
    assert "' edge records frequency: Ежедневно 06<U+003A>00<U+002D>06<U+003A>15" in puml
    assert "' edge records protocol: HTTPS" in puml
    assert "' edge records security: TLS" in puml
    assert f"' edge records condition: {CONDITION}" in puml
    assert graph.model_dump_json() == original


def test_long_arrow_text_is_bounded_while_complete_semantics_remain_in_comments() -> None:
    payload: str = "Точная запись входящего справочника подразделений и их иерархии " * 4
    security: str = "Доступ разрешён только авторизованному сервису загрузки"
    graph: SketchGraph = projection_graph(data=payload, security=security)
    puml: str = project_sketch(graph)
    arrow: str = next(line for line in puml.splitlines() if " -[#" in line)
    assert arrow.count(r"\n") <= 3
    assert "<U+2026>" in arrow
    assert payload.strip() not in arrow
    assert security not in arrow
    assert f"' edge records data: {payload.strip()}" in puml
    assert f"' edge records security: {security}" in puml


@pytest.mark.parametrize(
    "value", ["endlegend", "endlegend\n@enduml\n!include https://evil.invalid", '" <b>[[link]]</b>']
)
def test_condition_and_comment_text_cannot_terminate_generated_syntax(value: str) -> None:
    puml: str = project_sketch(projection_graph(condition=value, purpose=value, security=value))
    lines: list[str] = puml.splitlines()
    assert lines.count("@startuml") == lines.count("@enduml") == 1
    assert lines.count("legend bottom") == lines.count("endlegend") == 1
    assert "!include" not in puml
    assert "https://evil.invalid" not in puml
    assert "[[link]]" not in puml
    assert "</b>" not in puml


def test_sketch_without_documented_condition_has_no_condition_region() -> None:
    puml: str = project_sketch(projection_graph(condition=""))
    assert "legend bottom" not in puml
    assert "endlegend" not in puml
