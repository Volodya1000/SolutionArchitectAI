import re

from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    RequirementView,
)
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator


def source_location(
    locator: SourceLocator | LocatorView, versions: ExtractionPipelineVersions | None = None
) -> str:
    position: str = (
        str(locator.start) if locator.start == locator.end else f"{locator.start}-{locator.end}"
    )
    line: re.Match[str] | None = re.search(r"/line/(\d+)$", locator.path)
    if versions and versions.extraction_context_contract_version == "adaptive-context-2":
        # Machine labels should not tell the model which language to use.
        detail: str = f"/line/{line[1]}" if line else ""
        return " | ".join(
            value for value in (locator.section, f"{locator.kind} {position}{detail}") if value
        )
    return legacy_location(locator, position, line)


def legacy_location(
    locator: SourceLocator | LocatorView, position: str, line: re.Match[str] | None
) -> str:
    kind: str = {
        LocatorKind.PAGE: "страница",
        LocatorKind.PARAGRAPH: "абзац",
        LocatorKind.LINES: "строка",
        LocatorKind.TABLE_CELL: "ячейка таблицы",
    }[LocatorKind(locator.kind)]
    section: str = locator.section.replace(" | row ", ", строка ").replace(
        " | column ", ", столбец "
    )
    detail: str = f", строка {line[1]}" if line is not None else ""
    return ", ".join(value for value in (section, f"{kind} {position}{detail}") if value)


def humanize_source_labels(text: str, context: ClarificationContext) -> str:
    fragments: dict[str, ContextFragment] = {
        str(item.fragment_id): item for item in context.part.fragments
    }
    labels: dict[str, str] = {
        f"f{index}": source_location(item.locator, context.pipeline_versions)
        for index, item in enumerate(context.part.fragments)
    }
    labels.update(
        {
            alias: source_location(fragments[identifier].locator, context.pipeline_versions)
            for alias, identifier in context.source_aliases.items()
            if identifier in fragments
        }
    )
    requirements: dict[str, RequirementView] = {str(item.id): item for item in context.requirements}
    for alias, identifier in context.requirement_aliases.items():
        requirement: RequirementView | None = requirements.get(identifier)
        if requirement is not None and requirement.sources and requirement.sources[0].locator:
            labels[alias] = source_location(
                requirement.sources[0].locator, context.pipeline_versions
            )
            if (
                not context.pipeline_versions
                or context.pipeline_versions.extraction_context_contract_version
                == "adaptive-context-1"
            ):
                labels[alias] = "норма: " + labels[alias]
    if not labels:
        return text
    return re.sub(
        r"\b(?:"
        + "|".join(re.escape(key) for key in sorted(labels, key=len, reverse=True))
        + r")\b",
        lambda match: labels[match[0]],
        text,
    )
