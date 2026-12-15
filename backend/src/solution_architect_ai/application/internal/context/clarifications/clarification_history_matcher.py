from uuid import UUID

from solution_architect_ai.application.internal.context.clarifications.clarification_question_merge import (
    merge_sources,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
    requirement_basis_fingerprint,
    requirement_fingerprint,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    RequirementView,
    SourceRef,
)


class ClarificationHistoryMatcher:
    def __init__(
        self, fragments: tuple[ContextFragment, ...], requirements: tuple[RequirementView, ...]
    ) -> None:
        self.fragments: tuple[ContextFragment, ...] = fragments
        self.source_fingerprints: dict[str, str] = fragment_fingerprints(fragments)
        self.requirement_fingerprints: dict[UUID, str] = {
            requirement.id: requirement_fingerprint(requirement) for requirement in requirements
        }
        self.requirements: dict[str, list[RequirementView]] = {}
        requirement: RequirementView
        for requirement in requirements:
            self.requirements.setdefault(self.requirement_fingerprints[requirement.id], []).append(
                requirement
            )

    def rebind(self, question: ClarificationQuestion) -> ClarificationQuestion | None:
        rebound: ClarificationQuestion | None = self._rebind(question)
        if rebound is not None or question.parent_question_id is None:
            return rebound
        return self._same_version_remainder(question) or self._changed_remainder(question)

    def _same_version_remainder(
        self, question: ClarificationQuestion
    ) -> ClarificationQuestion | None:
        # Explicit residuals from older question data may lack fingerprints. Only
        # identical immutable source identities can supply a conservative fallback.
        if not all(
            any(
                (f.file_id, f.version_id, f.sha256, str(f.fragment_id))
                == (s.file_id, s.version_id, s.sha256, s.fragment_id)
                and s.quote in self.source_text(f.fragment_id)
                for f in self.fragments
            )
            for s in question.sources
        ):
            return None
        identifiers: list[UUID] = self.same_version_targets(question, question.sources)
        if not identifiers:
            return None
        return ClarificationQuestion.model_validate(
            question.model_dump() | {"requirement_ids": identifiers}
        )

    def _changed_remainder(self, question: ClarificationQuestion) -> ClarificationQuestion | None:
        file_ids: set[UUID] = {
            source.file_id for source in question.sources if source.file_id is not None
        }
        candidates: list[RequirementView] = self._requirements_from_files(file_ids)
        if not candidates:
            return None
        exact: list[RequirementView] = [
            item for item in candidates if overlaps_quote(item, question.sources)
        ]
        selected: list[RequirementView] = exact or candidates
        sources: list[SourceRef] = merge_sources(
            [source for item in selected for source in item.sources]
        )
        # Preserve the human-authored obligation to review; changed sources do not
        # establish that the unagreed scope has been answered by the old decision.
        return ClarificationQuestion.model_validate(
            question.model_dump()
            | {
                "status": "open",
                "basis": "Основания изменились: повторно рассмотрите открытый остаток.",
                "previous_basis": question.basis,
                "previous_sources": question.sources,
                "requirement_ids": [item.id for item in selected],
                "sources": sources,
                "source_fingerprints": {
                    source.fragment_id: self.source_fingerprints[source.fragment_id]
                    for source in sources
                },
                "requirement_fingerprints": {
                    item.id: self.requirement_fingerprints[item.id] for item in selected
                },
                "requirement_basis_fingerprints": {
                    item.id: requirement_basis_fingerprint(item) for item in selected
                },
            }
        )

    def _requirements_from_files(self, file_ids: set[UUID]) -> list[RequirementView]:
        return [
            item
            for group in self.requirements.values()
            for item in group
            if any(source.file_id in file_ids for source in item.sources)
        ]

    def _rebind(self, question: ClarificationQuestion) -> ClarificationQuestion | None:
        # Old snapshots without fingerprints cannot establish unchanged applicability.
        if not question.requirement_fingerprints or not question.source_fingerprints:
            return None
        sources: list[SourceRef] = []
        for source in question.sources:
            rebound: SourceRef | None = self.rebind_source(source, question.source_fingerprints)
            if rebound is None:
                return None
            sources.append(rebound)
        identifiers: list[UUID] = self.rebind_requirements(question, sources)
        if not identifiers:
            return None
        rebound_question: ClarificationQuestion = question.model_copy(deep=True)
        rebound_question.requirement_ids = identifiers
        rebound_question.sources = sources
        rebound_question.requirement_fingerprints = {
            identifier: self.requirement_fingerprints[identifier] for identifier in identifiers
        }
        rebound_question.requirement_basis_fingerprints = {
            requirement.id: requirement_basis_fingerprint(requirement)
            for matches in self.requirements.values()
            for requirement in matches
            if requirement.id in identifiers
        }
        rebound_question.source_fingerprints = {
            source.fragment_id: self.source_fingerprints[source.fragment_id] for source in sources
        }
        return rebound_question

    def rebind_requirements(
        self, question: ClarificationQuestion, sources: list[SourceRef]
    ) -> list[UUID]:
        identifiers: list[UUID] = []
        fingerprint: str
        for fingerprint in question.requirement_fingerprints.values():
            matches: list[RequirementView] = self.requirements.get(fingerprint, [])
            if len(matches) != 1:
                return self.same_version_targets(question, sources)
            identifiers.append(matches[0].id)
        return identifiers

    def same_version_targets(
        self, question: ClarificationQuestion, sources: list[SourceRef]
    ) -> list[UUID]:
        # Different grouping of the SAME immutable source clauses is not new grounds.
        if any(
            (old.version_id, old.sha256) != (new.version_id, new.sha256)
            for old, new in zip(question.sources, sources, strict=True)
        ):
            return []
        return [
            requirement.id
            for matches in self.requirements.values()
            for requirement in matches
            if any(
                (source.file_id, source.version_id, source.sha256, source.fragment_id)
                == (basis.file_id, basis.version_id, basis.sha256, basis.fragment_id)
                and bool(source.quote and basis.quote)
                and (source.quote in basis.quote or basis.quote in source.quote)
                for source in sources
                for basis in requirement.sources
            )
        ]

    def source_text(self, fragment_id: UUID) -> str:
        chunks: list[tuple[int, str]] = sorted(
            {
                (fragment.offset, fragment.text)
                for fragment in self.fragments
                if fragment.fragment_id == fragment_id
            }
        )
        return "".join(text for _, text in chunks)

    def rebind_source(self, source: SourceRef, fingerprints: dict[str, str]) -> SourceRef | None:
        fingerprint: str | None = fingerprints.get(source.fragment_id)
        matches: dict[UUID, ContextFragment] = {
            fragment.fragment_id: fragment
            for fragment in self.fragments
            if fingerprint is not None
            and self.source_fingerprints[str(fragment.fragment_id)] == fingerprint
            and source.quote in self.source_text(fragment.fragment_id)
        }
        if len(matches) != 1:
            return None
        fragment: ContextFragment = next(iter(matches.values()))
        return SourceRef(
            file_id=fragment.file_id,
            version_id=fragment.version_id,
            sha256=fragment.sha256,
            fragment_id=str(fragment.fragment_id),
            locator=LocatorView(
                kind=fragment.locator.kind.value,
                start=fragment.locator.start,
                end=fragment.locator.end,
                section=fragment.locator.section,
                path=fragment.locator.path,
            ),
            quote=source.quote,
            status=source.status,
            reason=source.reason,
        )


def overlaps_quote(requirement: RequirementView, sources: list[SourceRef]) -> bool:
    return any(
        old.quote and (old.quote in current.quote or current.quote in old.quote)
        for old in sources
        for current in requirement.sources
    )
