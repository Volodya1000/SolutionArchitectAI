"""A visible requirement number must belong to the exact cited fragment."""

from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.internal.context.discussion.discussion_citations import (
    DiscussionCitationStream,
)
from solution_architect_ai.application.internal.context.discussion.discussion_model_input import (
    DiscussionInputBuilder,
)
from solution_architect_ai.application.internal.models.discussion_context_models import (
    DiscussionContextManifest,
    DiscussionModelContext,
)
from solution_architect_ai.application.models.inbound.discussion_models import DiscussionView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


def prepare_sources(version: UUID, run: UUID, fragments: list[SourceRef]) -> PreparedDiscussion:
    subject: DiscussionView = DiscussionView(
        chat_id=uuid4(),
        kind="source",
        title="Срок хранения",
        analysis_id=run,
        requirement_id=None,
        version_id=version,
        fragment_id=UUID(fragments[0].fragment_id),
        version_ids=(version,),
        history_id=uuid4(),
        backlink="/documents",
    )
    context: DiscussionModelContext = DiscussionModelContext(
        subject=subject,
        candidate_sources=[],
        source_fragments=fragments,
        context_manifest=DiscussionContextManifest(
            included_fragment_ids=[source.fragment_id for source in fragments],
            omitted_fragment_count=0,
            omission_reason="",
        ),
        analysis=None,
    )
    return DiscussionInputBuilder(context).prepare()


def source(
    version: UUID, quote: str, status: EvidenceStatus = EvidenceStatus.VERIFIED
) -> SourceRef:
    return SourceRef(
        version_id=version,
        file_id=uuid4(),
        fragment_id=str(uuid4()),
        sha256="a" * 64,
        locator=None,
        quote=quote,
        status=status,
        reason=None,
    )


def render(basis: PreparedDiscussion, answer: str) -> str:
    stream: DiscussionCitationStream = DiscussionCitationStream(
        basis.references, requirement_codes=basis.requirement_codes
    )
    return "".join(stream.feed(c) for c in answer) + stream.feed("", final=True)


def test_adjacent_document_rows_link_only_to_their_own_version_and_fragment() -> None:
    version: UUID = uuid4()
    run: UUID = uuid4()
    first: SourceRef = source(version, "| R-03 | Хранить за 30 дней. |")
    second: SourceRef = source(version, "| R-04 | Выбрать дату. См. R-03. |")
    basis: PreparedDiscussion = prepare_sources(version, run, [first, second])
    answer: str = render(basis, "[R-03](ref:f0) и [R-04](ref:f1).")
    assert answer == (
        f"[R-03](/documents?version={version}&fragment={first.fragment_id}&run={run}) и "
        f"[R-04](/documents?version={version}&fragment={second.fragment_id}&run={run})."
    )


@pytest.mark.parametrize(
    "citation", ["[R-03](ref:f1)", "[R-99](ref:f1)", "[r1](ref:f1)", "[R-02](ref:f2)"]
)
def test_cross_reference_unverified_or_wrong_alias_cannot_declare_a_number(citation: str) -> None:
    version: UUID = uuid4()
    basis: PreparedDiscussion = prepare_sources(
        version,
        uuid4(),
        [
            source(version, "R-03. Хранить 30 дней."),
            source(version, "| R-04 | Выбрать дату. См. R-03 и R-99. |"),
            source(version, "R-02. Удалять.", EvidenceStatus.UNVERIFIED),
        ],
    )
    answer: str = render(basis, citation)
    assert "ссылка не подтверждена" in answer
    assert "/documents?" not in answer
