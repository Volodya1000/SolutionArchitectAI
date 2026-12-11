from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.proposal_acceptance import acceptance_record
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.workspace.decision_memory import (
    OriginIndex,
    decision_entry,
    origin_index,
    recorded_decision,
)
from solution_architect_ai.application.internal.context.chat.chat_context_builder import (
    select_context,
)
from solution_architect_ai.application.internal.context.discussion.decision_memory_context import (
    MemoryContext,
    fit_memory,
    prepare_memory,
)
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryEntry,
    DecisionMemoryView,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalStatus
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Decision,
    DecisionStatus,
)
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, SourcePin
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def accepted_record() -> tuple[ProposalRecord, ArchitectureModel]:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    candidate: ArchitectureModel = validated_candidate(record, base, codec)
    return replace(
        record,
        state=ProposalState.from_view(
            record.view.model_copy(
                update={
                    "status": ProposalStatus.ACCEPTED,
                    "accepted_version": 2,
                    "accepted_digest": record.view.candidate_digest,
                    "decision_actor_id": UUID(int=100),
                    "decision_actor_name": "Reviewing architect",
                    "decided_at": datetime.now(UTC),
                }
            )
        ),
    ), candidate


def entry_for(record: ProposalRecord, model: ArchitectureModel) -> DecisionMemoryEntry:
    index: OriginIndex = origin_index((record,), 2, JsonArchitectureCodec())
    decision: Decision = model.decisions[0]
    return decision_entry(model, decision, recorded_decision(decision, index))


def test_exact_receipt_preserves_message_alternative_and_evidence_without_changing_old_review() -> (
    None
):
    record: ProposalRecord
    model: ArchitectureModel
    record, model = accepted_record()
    original_json: str | None = record.candidate_json
    entry: DecisionMemoryEntry = entry_for(record, model)
    assert entry.origin is not None
    assert (entry.origin.proposal_id, entry.origin.chat_id, entry.origin.message_id) == (
        record.view.proposal_id,
        record.view.chat_id,
        record.view.message_id,
    )
    assert entry.decision == model.decisions[0]
    assert entry.requirements == model.requirements
    assert entry.sources == model.sources
    assert entry.decision.alternative == model.decisions[0].alternative
    assert entry.display_title == "Loader: R-01"
    assert entry.rationale == model.decisions[0].proposal.split("\n", 1)[1]
    assert entry.applicable
    assert not entry.missing_links
    assert JsonArchitectureCodec().encode(model) == original_json
    assert '"proposal_id"' not in (original_json or "")


@pytest.mark.parametrize("changed_input", ["object", "requirement", "source"])
def test_changed_transitive_input_retains_origin_but_excludes_accepted_grounds(
    changed_input: str,
) -> None:
    record: ProposalRecord
    model: ArchitectureModel
    record, model = accepted_record()
    if changed_input == "object":
        model = replace(
            model, objects=tuple(replace(value, name="Changed owner") for value in model.objects)
        )
    elif changed_input == "requirement":
        model = replace(model, requirements=(replace(model.requirements[0], revision=2),))
    else:
        source: SourcePin = model.requirements[0].evidence[0]
        model = replace(model, sources=(replace(source, quote="Different document statement"),))
    entry: DecisionMemoryEntry = entry_for(record, model)
    assert entry.origin is not None
    assert not entry.applicable
    assert "accepted_dependencies_changed" in entry.missing_links
    assert entry.requirements[0].original_text == "Load daily."
    assert entry.sources[0].quote == "Load daily."


def test_hypothesis_and_legacy_records_keep_their_status_and_never_invent_message_links() -> None:
    record: ProposalRecord
    model: ArchitectureModel
    record, model = accepted_record()
    hypothesis: Decision = replace(model.decisions[0], id=uuid4(), status=DecisionStatus.PROPOSED)
    legacy: Decision = replace(model.decisions[0], id=uuid4())
    for decision in (hypothesis, legacy):
        entry: DecisionMemoryEntry = decision_entry(model, decision, None)
        assert entry.origin is None
        assert entry.decision.status == decision.status
        assert "original_message_unrecorded" in entry.missing_links
        assert not entry.applicable
    assert not origin_index((record,), 1, JsonArchitectureCodec())
    duplicate: ProposalRecord = replace(
        record,
        state=ProposalState.from_view(record.view.model_copy(update={"proposal_id": uuid4()})),
    )
    index: OriginIndex = origin_index((record, duplicate), 2, JsonArchitectureCodec())
    assert recorded_decision(model.decisions[0], index) is None


def test_pinned_historical_context_keeps_old_quote_and_precise_message_reference() -> None:
    record: ProposalRecord
    model: ArchitectureModel
    record, model = accepted_record()
    entry: DecisionMemoryEntry = entry_for(record, model)
    assert model.scope is not None
    snapshot: DecisionMemoryView = DecisionMemoryView(
        task_id=model.scope.task_id,
        version=2,
        model_digest="a" * 64,
        created_at=record.view.created_at,
        decisions=(entry,),
        accepted_grounds=(),
    )
    prepared: PreparedDiscussion | None = prepare_memory(snapshot, entry.decision.id, None)
    assert prepared is not None
    context: MemoryContext = MemoryContext.model_validate_json(prepared.messages[-1].content)
    assert context.version == 2
    assert context.decisions[0].sources[0].quote == "Load daily."
    assert context.decisions[0].alternative == entry.decision.alternative
    assert (
        prepared.references["mm0"]
        == f"/chats/{record.view.chat_id}#message-{record.view.message_id}"
    )
    assert prepared.references["mf0_0"].startswith(
        f"/documents?version={entry.sources[0].version_id}&fragment={entry.sources[0].fragment_id}"
    )
    assert prepared.messages[-1].role == MessageRole.USER


def test_optional_memory_respects_actual_token_budget_without_blocking_chat() -> None:
    record: ProposalRecord
    model: ArchitectureModel
    record, model = accepted_record()
    entry: DecisionMemoryEntry = entry_for(record, model)
    source: SourcePin = entry.sources[0]
    entry = entry.model_copy(
        update={"sources": (replace(source, quote="repeated evidence " * 800),)}
    )
    snapshot: DecisionMemoryView = DecisionMemoryView(
        task_id=uuid4(),
        version=2,
        model_digest="a" * 64,
        created_at=record.view.created_at,
        decisions=(entry,),
        accepted_grounds=(),
    )
    prepared: PreparedDiscussion | None = prepare_memory(snapshot, None, None)
    assert prepared is not None
    question: MessageView = MessageView(
        id=uuid4(), role=MessageRole.USER, content="Hello", position=1, incomplete=False
    )
    tokens: LangChainTokenCounter = LangChainTokenCounter(2)
    budget: int = 5376
    fitted: PreparedDiscussion = fit_memory(prepared, [question], budget, tokens)
    selected: list[MessageView] = select_context([question], budget, tokens, fitted.messages)
    assert tokens.count(selected) <= budget
    context: MemoryContext = MemoryContext.model_validate_json(fitted.messages[-1].content)
    assert context.decisions == []
    assert context.omitted_decisions == 1
    assert not fitted.references
    tight: PreparedDiscussion = fit_memory(prepared, [question], tokens.count([question]), tokens)
    assert not tight.messages
    assert not tight.references


def test_rule_links_retain_accepted_revision_when_the_rule_changes() -> None:
    record: ProposalRecord
    model: ArchitectureModel
    record, model = accepted_record()
    rule: ArchitectureRule = ArchitectureRule(
        id=uuid4(),
        revision=1,
        code="SEC-01",
        text="Use the protected interface.",
        summary="Protected transport",
        mandatory=True,
        evidence=model.requirements[0].evidence,
    )
    decision: Decision = replace(model.decisions[0], rule_refs=(EntityRevision(rule.id, 1),))
    accepted: ArchitectureModel = replace(model, rules=(rule,), decisions=(decision,))
    record = replace(record, candidate_json=JsonArchitectureCodec().encode(accepted))
    current: ArchitectureModel = replace(
        accepted, rules=(replace(rule, revision=2, text="Use mutual TLS."),)
    )
    entry: DecisionMemoryEntry = entry_for(record, current)
    assert entry.rules == (rule,)
    assert entry.origin is not None
    assert not entry.applicable
    assert "accepted_dependencies_changed" in entry.missing_links
