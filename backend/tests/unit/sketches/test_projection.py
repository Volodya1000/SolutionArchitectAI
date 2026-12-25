from backend.test_helpers.sketch_generation import SOURCE_TEXT, context_fixture, response_fixture
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEvidence,
    SketchGraph,
    SketchNode,
    SketchSource,
)
from solution_architect_ai.infrastructure.rendering.sketch_diagram_generator import (
    project_sketch,
)


def test_projector_escapes_code_and_preserves_human_labels_without_identity_noise() -> None:
    response: SketchResponse = response_fixture()
    label: str = 'Север "\n!include https://example.invalid <b>[[link]]'
    node: SketchNode = SketchNode(**{**response.nodes[0].model_dump(), "label": label})
    graph: SketchGraph = SketchGraph(
        **{**response.model_dump(), "nodes": (node, response.nodes[1])},
        sources=sketch_sources(context_fixture()),
    )
    puml: str = project_sketch(graph)
    assert puml == project_sketch(graph)
    assert "!include" not in puml
    assert "https://" not in puml
    assert "[[link]]" not in puml
    assert "<U+0022>" in puml
    assert "as n_6e6f727468" in puml
    assert '"north:' not in puml
    assert "a" * 64 not in puml
    assert "Складские остатки" in puml
    assert puml.count("@startuml") == puml.count("@enduml") == 1


def test_projection_safe_aliases_are_unique_for_hyphens_and_underscores() -> None:
    response: SketchResponse = response_fixture()
    first: SketchNode = SketchNode(**{**response.nodes[0].model_dump(), "id": "source-node"})
    second: SketchNode = SketchNode(**{**response.nodes[1].model_dump(), "id": "source_node"})
    edge: SketchEdge = SketchEdge(
        **{**response.edges[0].model_dump(), "source": first.id, "target": second.id}
    )
    graph: SketchGraph = SketchGraph(
        **{**response.model_dump(), "nodes": (first, second), "edges": (edge,)},
        sources=sketch_sources(context_fixture()),
    )
    puml: str = project_sketch(graph)
    assert "n_736f757263652d6e6f6465" in puml
    assert "n_736f757263655f6e6f6465" in puml
    assert "as n_source-node" not in puml


def test_revision_condition_is_visible_and_keeps_source_evidence() -> None:
    response: SketchResponse = response_fixture()
    source_text: str = SOURCE_TEXT + " Данные источника готовы к передаче."
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote=source_text),)
    source_edge: SketchEdge = SketchEdge(**{**response.edges[0].model_dump(), "evidence": evidence})
    response = SketchResponse(**{**response.model_dump(), "edges": (source_edge,)})
    sources: tuple[SketchSource, ...] = sketch_sources(context_fixture(source_text))
    original: SketchGraph = SketchGraph(**response.model_dump(), sources=sources)
    changed: SketchEdge = SketchEdge(
        **{
            **response.edges[0].model_dump(),
            "condition": "Данные источника готовы к передаче",
        }
    )
    revision: SketchGraph = SketchGraph(
        **{
            **response.model_dump(),
            "edges": (changed,),
        },
        sources=sources,
    )
    before: str = project_sketch(original)
    after: str = project_sketch(revision)
    assert before != after
    assert "Условие<U+003A> Данные источника" in after
    assert "готовы к передаче" in after.replace(r"\n", " ")
    assert original.edges[0].condition == ""
    assert revision.edges[0].evidence == original.edges[0].evidence
    assert revision.sources == original.sources
    assert "legend bottom" in after
    assert "skinparam legendBackgroundColor #E4F6ED" in after
    arrow: str = next(line for line in after.splitlines() if " -[#" in line)
    assert "Условие" not in arrow
    assert "title " not in after
