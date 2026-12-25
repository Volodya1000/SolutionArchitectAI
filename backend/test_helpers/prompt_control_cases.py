from hashlib import sha256
from typing import Final
from uuid import UUID, uuid4

from backend.test_helpers.clarification_models import referenced_requirement
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)
from solution_architect_ai.domain.requirements import RequirementCategory

PROFILE: Final = ModelProfile("test", StructuredMode.JSON_TEXT, 1048576, 16384, 512, 32768, False)
READING: Final[str] = (
    "Диспетчер читает расписание из справочника через адаптер. Формат запроса пока не определён."
)


def reading_context(*, business_gate: bool = False) -> ClarificationContext:
    body: str = READING + (
        " Оператор использует результат для допуска посетителя. Право использовать результат для допуска пока не определено."
        if business_gate
        else ""
    )
    fragment: DocumentFragment = DocumentFragment(
        UUID(int=4), body, SourceLocator(LocatorKind.LINES, 1, 1)
    )
    document: ParsedDocument = ParsedDocument(
        UUID(int=2),
        UUID(int=3),
        sha256(body.encode()).hexdigest(),
        "documents-v1",
        body,
        (fragment,),
    )
    requirement: RequirementView = referenced_requirement(document, fragment)
    # Preserve the two original source ranges used by narrow #14-15.
    quotes: list[str] = [body[:58], body[58:91]] + ([body[91:]] if business_gate else [])
    requirement.sources = [
        requirement.sources[0].model_copy(update={"quote": quote}) for quote in quotes
    ]
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    return builder.build_fragments(
        builder.build((document,), [requirement], [], [], PROFILE).part.fragments,
        [requirement],
        [],
        [],
        PROFILE,
        pipeline_versions=current_extraction_pipeline_versions(),
    )


def operation_context(result: str, rule: str) -> ClarificationContext:
    cells: tuple[DocumentFragment, ...] = tuple(
        DocumentFragment(
            UUID(int=i + 10),
            text,
            SourceLocator(LocatorKind.TABLE_CELL, i, i, path=f"/table/1/row/2/cell/{i}"),
        )
        for i, text in enumerate(("Передача", "Акт готов", result), 1)
    )
    fragments: tuple[DocumentFragment, ...] = (
        *cells,
        DocumentFragment(UUID(int=14), rule, SourceLocator(LocatorKind.PARAGRAPH, 4, 4)),
    )
    body: str = "\n".join(f.text for f in fragments)
    document: ParsedDocument = ParsedDocument(
        UUID(int=1), UUID(int=2), sha256(body.encode()).hexdigest(), "documents-v1", body, fragments
    )
    requirements: list[RequirementView] = [referenced_requirement(document, f) for f in fragments]
    row: RequirementView = RequirementView(
        id=uuid4(),
        category=RequirementCategory.FUNCTIONAL,
        original_text="\n".join(f.text for f in cells),
        normalized_text="\n".join(f.text for f in cells),
        sources=[r.sources[0] for r in requirements[:3]],
    )
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    return builder.build_fragments(
        builder.build((document,), requirements, [], [], PROFILE).part.fragments,
        [row, requirements[3]],
        [],
        [],
        PROFILE,
        pipeline_versions=current_extraction_pipeline_versions(),
    )
