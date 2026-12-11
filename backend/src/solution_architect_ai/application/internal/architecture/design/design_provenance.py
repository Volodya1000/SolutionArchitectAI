"""Typed dependency references retained from every exact cited design fact."""

from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance, SubjectKind


def cited_provenance(context: DesignContext, statement: str, cited: set[str]) -> Provenance:
    aliases: tuple[DesignAlias, ...] = tuple(
        DesignReferenceResolver(context).resolve_alias(item) for item in sorted(cited)
    )
    return Provenance(
        "ai",
        "architecture-design",
        source_ids=tuple(sorted({pin.id for alias in aliases for pin in alias.pins}, key=str)),
        basis=(
            statement,
            f"context:{context.input_digest}",
            *(
                f"analysis:{alias.analysis_ref.kind}:{alias.analysis_ref.id}:{alias.analysis_ref.revision}"
                for alias in aliases
                if alias.analysis_ref is not None
            ),
        ),
        subject_refs=tuple(
            alias.ref
            for alias in aliases
            if alias.ref.kind in {SubjectKind.OBJECT, SubjectKind.RELATIONSHIP}
        ),
        requirement_refs=tuple(
            sorted(
                {
                    context.requirement_ref,
                    *(
                        EntityRevision(alias.ref.id, alias.ref.revision)
                        for alias in aliases
                        if alias.ref.kind == SubjectKind.REQUIREMENT and alias.analysis_ref is None
                    ),
                },
                key=lambda item: (str(item.id), item.revision),
            )
        ),
        rule_refs=tuple(
            EntityRevision(alias.ref.id, alias.ref.revision)
            for alias in aliases
            if alias.ref.kind == SubjectKind.RULE
        ),
        decision_refs=tuple(
            EntityRevision(alias.ref.id, alias.ref.revision)
            for alias in aliases
            if alias.ref.kind == SubjectKind.DECISION
        ),
    )
