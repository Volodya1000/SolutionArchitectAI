from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue, TypeAdapter

from backend.test_helpers.data_flows import (
    DAILY_FLOW,
    DATA,
    REFERENCE,
    REFERENCE_FLOW,
    alias,
    data_record,
    data_response,
)
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.applicability.review import (
    applicability_snapshot,
    checked_review,
)
from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
    merged_attributes,
)
from solution_architect_ai.application.internal.architecture.data.data_discussion import (
    data_discussion,
)
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    focus_data_subject,
)
from solution_architect_ai.application.internal.architecture.proposals.data_projection import (
    data_html,
    model_data,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityAudit,
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DataFlowOperation,
    DataSetOperation,
    DesignCitation,
    DesignClaim,
    DesignDataProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
)
from solution_architect_ai.application.models.inbound.data_models import (
    ModelData,
    ModelDataDiscussion,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.discussion_models import ModelDataSubject
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.dependency_graph import dependent_subjects
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    Relationship,
    View,
    ViewEdge,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.fake_llm.design import design_answer


def test_persisted_data_proposal_preserves_other_flow_and_properties_at_acceptance() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    context: DesignContext
    response: DesignResponse
    record, base, context, response = data_record()
    candidate: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    assert next(item for item in candidate.relationships if item.id == DAILY_FLOW) == next(
        replace(
            item, attributes=tuple(sorted(item.attributes, key=lambda attribute: attribute.name))
        )
        for item in base.model.relationships
        if item.id == DAILY_FLOW
    )
    assert next(item for item in candidate.objects if item.id == DATA) == next(
        replace(
            item, attributes=tuple(sorted(item.attributes, key=lambda attribute: attribute.name))
        )
        for item in base.model.objects
        if item.id == DATA
    )
    directory: ArchitectureObject = next(item for item in candidate.objects if item.id == REFERENCE)
    assert directory.revision == 2
    assert directory.attributes == (
        Attribute("classification", "Internal"),
        Attribute("periodicity", "On change"),
        Attribute("readiness", "Ready at 08:00"),
    )
    flow: Relationship = next(item for item in candidate.relationships if item.id == REFERENCE_FLOW)
    assert flow.attributes == (
        Attribute("encoding", "Windows-1251"),
        Attribute("periodicity", "On change"),
        Attribute("transfer_window", "08:00-09:00"),
    )
    assert flow.id == REFERENCE_FLOW
    assert flow.source_id == base.model.objects[1].id
    assert flow.target_id == base.model.objects[0].id
    assert response.model_dump_json() == record.response_json
    assert context.design_scope == "data_flows"


def test_catalog_matrix_graph_and_view_edges_share_identity_direction_and_data() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = data_record()
    candidate: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    source: DraftDiagramSource = DraftDiagramSource(version=2, digest="b" * 64)
    projected: ModelData = model_data(
        candidate, source, record.view.task_id, "b" * 64, "Черновик №2"
    )
    assert [(row.id, row.name) for row in projected.data_sets] == [
        (DATA, "Daily sales"),
        (REFERENCE, "Directory"),
    ]
    assert [
        (row.id, row.source.id, row.target.id, tuple(data.id for data in row.data_sets))
        for row in projected.flows
    ] == [
        (DAILY_FLOW, base.model.objects[0].id, base.model.objects[1].id, (DATA,)),
        (REFERENCE_FLOW, base.model.objects[1].id, base.model.objects[0].id, (REFERENCE,)),
    ]
    assert [
        (edge.relationship_id, edge.source_id, edge.target_id, edge.data_ids)
        for edge in projected.diagram.edges
    ] == [
        (row.id, row.source.id, row.target.id, tuple(data.id for data in row.data_sets))
        for row in projected.flows
    ]
    nodes: dict[UUID, UUID] = {node.object_id: node.id for node in candidate.views[0].nodes}
    assert sorted(
        [
            (edge.relationship_id, edge.source_node_id, edge.target_node_id)
            for edge in candidate.views[0].edges
        ],
        key=lambda entry: str(entry[0]),
    ) == [
        (DAILY_FLOW, nodes[base.model.objects[0].id], nodes[base.model.objects[1].id]),
        (REFERENCE_FLOW, nodes[base.model.objects[1].id], nodes[base.model.objects[0].id]),
    ]
    assert projected.flows[1].usages[0].instance_id == next(
        edge.id for edge in candidate.views[0].edges if edge.relationship_id == REFERENCE_FLOW
    )


def test_null_keeps_optional_properties_and_explicit_clear_survives_serialization() -> None:
    record: ProposalRecord
    context: DesignContext
    response: DesignResponse
    record, _, context, response = data_record()
    assert isinstance(response.result, DesignDataProposal)
    operation: DataSetOperation = DataSetOperation.model_validate(
        response.result.operations[0].model_dump()
        | {
            "readiness": None,
            "storage_ref": None,
            "clear_fields": ["classification"],
        }
    )
    result: DesignDataProposal = DesignDataProposal.model_validate(
        response.result.model_dump() | {"operations": [operation, response.result.operations[1]]}
    )
    updated: DesignResponse = DesignResponse.model_validate_json(
        DesignResponse(result=result).model_dump_json()
    )
    candidate: DesignPreview = preview(
        context, updated, record.view.proposal_id, JsonArchitectureCodec()
    )
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    directory: ArchitectureObject = next(
        item for item in candidate.candidate.objects if item.id == REFERENCE
    )
    assert directory.storage_id is None
    assert directory.attributes == (
        Attribute("readiness", "Ready at 06:00"),
        Attribute("periodicity", "On change"),
        Attribute("storage_description", "Не сохраняется"),
    )


def test_selected_subject_must_exist_and_be_updated_by_the_proposal() -> None:
    context: DesignContext
    response: DesignResponse
    _, _, context, response = data_record()
    with pytest.raises(ArchitectureFailure, match="отсутствуют"):
        focus_data_subject(context, uuid4())
    focused: DesignContext = focus_data_subject(context, DAILY_FLOW)
    result: DesignPreview = preview(focused, response, uuid4(), JsonArchitectureCodec())
    assert result.status == "invalid"
    assert result.diagnostics[0].message == "selected_data_subject_not_updated"


def test_stale_data_base_cannot_accept_the_previously_reviewed_candidate() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = data_record()
    changed: ArchitectureModel = replace(base.model, name="Changed after preview")
    with pytest.raises(ArchitectureFailure, match="Контекст"):
        validated_candidate(record, replace(base, model=changed), JsonArchitectureCodec())


def test_html_export_escapes_model_text_and_is_deterministic() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = data_record()
    unsafe: ArchitectureModel = replace(
        base.model,
        objects=tuple(
            replace(item, name='<script>alert("x")</script>') if item.id == DATA else item
            for item in base.model.objects
        ),
    )
    result: ModelData = model_data(
        unsafe,
        DraftDiagramSource(version=1, digest="d" * 64),
        record.view.task_id,
        "d" * 64,
        "Черновик №1",
    )
    html: str = data_html(result)
    assert "<script>" not in html
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in html
    assert str(REFERENCE_FLOW) in html
    assert data_html(result).encode() == html.encode()


def test_unresolved_rule_and_unverified_selected_source_cannot_make_a_ready_data_candidate() -> (
    None
):
    context: DesignContext
    response: DesignResponse
    _, _, context, response = data_record()
    rule: ArchitectureRule = ArchitectureRule(
        uuid4(),
        1,
        "DATA-RULE",
        "Load daily.",
        "Review data transfer scope.",
        True,
        evidence=context.model.requirements[0].evidence,
    )
    scoped: DesignContext = build_context(
        replace(context.model, rules=(rule,)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="data_flows",
    )
    stopped: DesignPreview = preview(scoped, response, uuid4(), JsonArchitectureCodec())
    assert stopped.status == "needs_input"
    assert stopped.candidate is None
    assert [issue.code for issue in stopped.diagnostics] == ["support_applicability_unknown"]
    pin: SourcePin = replace(
        context.model.requirements[0].evidence[0], evidence_status=EvidenceStatus.UNVERIFIED
    )
    requirement: Requirement = replace(context.model.requirements[0], evidence=(pin,))
    unverified: DesignContext = build_context(
        replace(context.model, sources=(pin,), requirements=(requirement,)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="data_flows",
    )
    stopped = preview(unverified, response, uuid4(), JsonArchitectureCodec())
    assert stopped.status == "needs_input"
    assert [issue.code for issue in stopped.diagnostics] == ["mandatory_support_unverified"]


def test_applicable_data_rule_needs_full_citation_and_persisted_human_semantic_review() -> None:
    context: DesignContext
    response: DesignResponse
    _, _, context, response = data_record()
    rule: ArchitectureRule = ArchitectureRule(
        uuid4(),
        1,
        "DATA-RULE",
        "Load daily.",
        "Review data transfer scope.",
        True,
        evidence=context.model.requirements[0].evidence,
    )
    scoped: DesignContext = build_context(
        replace(context.model, rules=(rule,)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="data_flows",
    )
    proposal_id: UUID = uuid4()
    choice: ApplicabilityChoice = ApplicabilityChoice(
        kind=SubjectKind.RULE,
        id=rule.id,
        revision=1,
        applicability=Applicability.APPLICABLE,
        semantic_reviewed=True,
        reason="Architect reviewed this transfer against the full rule.",
    )
    audit: ApplicabilityAudit = ApplicabilityAudit(uuid4(), "Architect", datetime.now(UTC), uuid4())
    review: ApplicabilityReview = checked_review(
        scoped,
        response,
        proposal_id,
        (choice,),
        audit=audit,
        expected_snapshot=applicability_snapshot(scoped, response, proposal_id),
    )
    missing: DesignPreview = preview(
        scoped, response, proposal_id, JsonArchitectureCodec(), applicability=review
    )
    assert missing.status == "needs_input"
    assert [issue.code for issue in missing.diagnostics] == ["mandatory_support_missing"]
    assert isinstance(response.result, DesignDataProposal)
    rationale: DesignClaim = DesignClaim(
        statement=response.result.rationale.statement,
        evidence=(
            *response.result.rationale.evidence,
            DesignCitation(ref=alias(scoped, rule.id), quote="Load daily."),
        ),
    )
    cited: DesignResponse = DesignResponse(
        result=DesignDataProposal.model_validate(
            response.result.model_dump() | {"rationale": rationale}
        )
    )
    stale: DesignPreview = preview(
        scoped, cited, proposal_id, JsonArchitectureCodec(), applicability=review
    )
    assert stale.status == "needs_input"
    assert stale.diagnostics[0].code == "applicability_review_stale"
    review = checked_review(
        scoped,
        cited,
        proposal_id,
        (choice,),
        audit=audit,
        expected_snapshot=applicability_snapshot(scoped, cited, proposal_id),
    )
    ready: DesignPreview = preview(
        scoped, cited, proposal_id, JsonArchitectureCodec(), applicability=review
    )
    assert ready.status == "ready", ready.diagnostics
    assert ready.candidate is not None
    assert [check.id for check in ready.candidate.checks] == [review.id]
    assert (
        SubjectRef(SubjectKind.CHECK, review.id)
        in ready.candidate.decisions[-1].provenance.subject_refs
    )


def test_documentary_attribute_aliases_remain_readable_without_rewriting_source_model() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = data_record()
    data: ArchitectureObject = replace(
        next(item for item in base.model.objects if item.id == DATA),
        storage_id=None,
        attributes=(
            Attribute("классификация", "Конфиденциальные финансовые данные"),
            Attribute("хранение", "Не сохраняется"),
            Attribute("срок_хранения_продаж", "30 календарных дней"),
            Attribute("состав", ("Продажи", "Дата расчёта")),
        ),
    )
    flow: Relationship = replace(
        base.model.relationships[0],
        attributes=(Attribute("когда", "При запуске и ежедневно в 06:00"),),
    )
    model: ArchitectureModel = replace(
        base.model,
        objects=tuple(data if item.id == DATA else item for item in base.model.objects),
        relationships=(flow, base.model.relationships[1]),
    )
    result: ModelData = model_data(
        model,
        DraftDiagramSource(version=1, digest="d" * 64),
        record.view.task_id,
        "d" * 64,
        "Черновик №1",
    )
    assert result.data_sets[0].classification == "Конфиденциальные финансовые данные"
    assert result.data_sets[0].storage is None
    assert result.data_sets[0].storage_description == "Не сохраняется"
    assert result.data_sets[0].retention_period == "30 календарных дней"
    assert result.data_sets[0].composition == "Продажи, Дата расчёта"
    assert result.flows[0].periodicity == "При запуске и ежедневно в 06:00"
    assert data.attributes == next(item for item in model.objects if item.id == DATA).attributes
    assert "Не сохраняется" in data_html(result)


def test_new_data_and_flow_use_local_bindings_and_do_not_replace_existing_records() -> None:
    context: DesignContext
    response: DesignResponse
    _, _, context, response = data_record()
    assert isinstance(response.result, DesignDataProposal)
    new_data: DataSetOperation = DataSetOperation.model_validate(
        response.result.operations[0].model_dump() | {"existing_ref": None, "name": "New directory"}
    )
    new_flow: DataFlowOperation = DataFlowOperation.model_validate(
        response.result.operations[1].model_dump() | {"existing_ref": None, "name": "New delivery"}
    )
    result: DesignResponse = DesignResponse(
        result=DesignDataProposal.model_validate(
            response.result.model_dump() | {"operations": [new_data, new_flow]}
        )
    )
    proposal_id: UUID = uuid4()
    candidate: DesignPreview = preview(context, result, proposal_id, JsonArchitectureCodec())
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    assert len(candidate.candidate.objects) == 5
    assert len(candidate.candidate.relationships) == 3
    bindings: dict[str, UUID] = {item.local_key: item.id for item in candidate.bindings}
    assert next(
        item for item in candidate.candidate.relationships if item.id == bindings["directory_flow"]
    ).semantics.data_ids == (bindings["directory"],)
    assert {flow.id for flow in context.model.relationships}.issubset(
        {flow.id for flow in candidate.candidate.relationships}
    )
    persisted: DesignPreview = preview(
        context,
        DesignResponse.model_validate_json(result.model_dump_json()),
        proposal_id,
        JsonArchitectureCodec(),
    )
    assert persisted.candidate_digest == candidate.candidate_digest
    assert persisted.diff == candidate.diff


def test_storage_data_endpoint_is_preserved_as_the_directed_flow_source() -> None:
    context: DesignContext
    response: DesignResponse
    _, _, context, response = data_record()
    assert isinstance(response.result, DesignDataProposal)
    operation: DataFlowOperation = DataFlowOperation.model_validate(
        response.result.operations[1].model_dump()
        | {"source_ref": alias(context, DATA), "data_refs": [alias(context, REFERENCE)]}
    )
    result: DesignResponse = DesignResponse(
        result=DesignDataProposal.model_validate(
            response.result.model_dump() | {"operations": [operation]}
        )
    )
    candidate: DesignPreview = preview(context, result, uuid4(), JsonArchitectureCodec())
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    flow: Relationship = next(
        item for item in candidate.candidate.relationships if item.id == REFERENCE_FLOW
    )
    assert flow.source_id == DATA
    edge: ViewEdge = next(
        item
        for item in candidate.candidate.views[0].edges
        if item.relationship_id == REFERENCE_FLOW
    )
    assert (
        next(
            item.object_id
            for item in candidate.candidate.views[0].nodes
            if item.id == edge.source_node_id
        )
        == DATA
    )


def test_alias_group_update_and_clear_do_not_resurrect_previous_documentary_value() -> None:
    attributes: tuple[Attribute, ...] = (
        Attribute("классификация", "Конфиденциально"),
        Attribute("когда", "06:00"),
        Attribute("encoding", "UTF-8"),
    )
    updated: tuple[Attribute, ...] = merged_attributes(
        attributes, {"classification": "Внутреннее", "periodicity": "08:00"}
    )
    assert updated == (
        Attribute("encoding", "UTF-8"),
        Attribute("classification", "Внутреннее"),
        Attribute("periodicity", "08:00"),
    )
    cleared: tuple[Attribute, ...] = merged_attributes(attributes, {"classification": None})
    assert cleared == (Attribute("когда", "06:00"), Attribute("encoding", "UTF-8"))
    assert attribute_text(cleared, "classification") is None


def test_fake_data_response_passes_the_same_evidence_and_candidate_contract() -> None:
    context: DesignContext
    _, _, context, _ = data_record()
    context = focus_data_subject(context, REFERENCE_FLOW)
    encoded: str | None = design_answer(
        {"messages": [{"role": "user", "content": context.manifest_json}]}
    )
    assert encoded is not None
    response: DesignResponse = DesignResponse.model_validate_json(encoded)
    assert isinstance(response.result, DesignDataProposal)
    assert response.result.operations[0].existing_ref == alias(context, REFERENCE_FLOW)
    candidate: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    flow: Relationship = next(
        item for item in candidate.candidate.relationships if item.id == REFERENCE_FLOW
    )
    assert (
        attribute_text(flow.attributes, "readiness")
        == "Справочник должен быть готов до обработки продаж."
    )
    assert attribute_text(flow.attributes, "transfer_window") == "08:00-09:00"


def test_cited_decision_revision_reaches_new_data_and_its_accepted_decision() -> None:
    context: DesignContext
    response: DesignResponse
    _, _, context, response = data_record()
    cited: Decision = Decision(
        uuid4(),
        "Prefer the protected data store.",
        "Use a separate store.",
        context.model.objects[0].provenance,
        status=DecisionStatus.ACCEPTED,
        revision=3,
    )
    context = build_context(
        replace(context.model, decisions=(cited,)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="data_flows",
    )
    assert isinstance(response.result, DesignDataProposal)
    rationale: DesignClaim = DesignClaim(
        statement=response.result.rationale.statement,
        evidence=(
            *response.result.rationale.evidence,
            DesignCitation(ref=alias(context, cited.id), quote=cited.proposal),
        ),
    )
    operation: DataSetOperation = DataSetOperation.model_validate(
        response.result.operations[0].model_dump()
        | {"existing_ref": None, "name": "New protected data"}
    )
    response = DesignResponse(
        result=DesignDataProposal.model_validate(
            response.result.model_dump() | {"rationale": rationale, "operations": [operation]}
        )
    )
    candidate: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    added: ArchitectureObject = next(
        item for item in candidate.candidate.objects if item.name == "New protected data"
    )
    decision: Decision = next(item for item in candidate.candidate.decisions if item.id != cited.id)
    assert added.provenance.decision_refs == (EntityRevision(cited.id, 3),)
    assert decision.provenance.decision_refs == (EntityRevision(cited.id, 3),)
    affected: tuple[SubjectRef, ...] = dependent_subjects(
        candidate.candidate, (SubjectRef(SubjectKind.DECISION, cited.id, 3),)
    )
    assert SubjectRef(SubjectKind.OBJECT, added.id, 1) in affected
    assert SubjectRef(SubjectKind.DECISION, decision.id, 1) in affected


def test_catalog_data_without_flows_and_a_flow_in_another_view_remain_discussable() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = data_record()
    source: DraftDiagramSource = DraftDiagramSource(version=1, digest="a" * 64)
    unrelated_view: View = replace(base.model.views[0], id=uuid4(), nodes=(), edges=())
    data: ModelData = model_data(base.model, source, record.view.task_id, "a" * 64, "Черновик №1")
    flow_context: ModelDataDiscussion = data_discussion(
        data,
        ModelDataSubject(
            kind="model_data", source=source, subject_id=REFERENCE_FLOW, view_id=unrelated_view.id
        ),
        (),
        unrelated_view,
    )
    assert [item.id for item in flow_context.flows] == [REFERENCE_FLOW]
    no_flows: ArchitectureModel = replace(base.model, relationships=(), views=(unrelated_view,))
    data = model_data(no_flows, source, record.view.task_id, "a" * 64, "Черновик №1")
    data_context: ModelDataDiscussion = data_discussion(
        data,
        ModelDataSubject(
            kind="model_data", source=source, subject_id=REFERENCE, view_id=unrelated_view.id
        ),
        (),
        unrelated_view,
    )
    assert data_context.title == "Directory"
    assert [item.id for item in data_context.data_sets] == [REFERENCE]
    assert data_context.flows == ()


def test_compact_data_input_preserves_nonselected_answers_risks_and_pin_identity() -> None:
    context: DesignContext
    _, _, context, _ = data_record()
    question: AnalysisQuestion = AnalysisQuestion(
        uuid4(),
        "other-window",
        2,
        "When is other data ready?",
        "Operator evidence",
        "Sequence the data loads",
        False,
        (uuid4(),),
        (),
        status="answered",
    )
    answer: AnalysisAnswer = AnalysisAnswer(
        uuid4(),
        uuid4(),
        question.id,
        2,
        uuid4(),
        "answer",
        "Confirmed at 05:00.",
        "Documented schedule",
        uuid4(),
        "Architect",
        datetime.now(UTC),
        question.requirement_ids,
        resolution="confirmed",
    )
    risk: AnalysisRisk = AnalysisRisk(
        uuid4(),
        answer.decision_id,
        "Late reference data delays sales.",
        "Check readiness before processing.",
        status="open",
    )
    analysis: AnalysisSnapshot = AnalysisSnapshot(
        answer.run_id,
        3,
        4,
        "d" * 64,
        (context.requirement_ref,),
        questions=(question,),
        answers=(answer,),
        risks=(risk,),
    )
    context = build_context(
        replace(context.model, analysis=analysis),
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="data_flows",
    )
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(context.manifest_json)
    analysis_payload: JsonValue = manifest.model["analysis"]
    assert isinstance(analysis_payload, dict)
    assert analysis_payload["cycle"] == 3
    expected_questions: JsonValue = JSON_ADAPTER.validate_json(
        TypeAdapter(tuple[AnalysisQuestion, ...]).dump_json((question,))
    )
    expected_answers: JsonValue = JSON_ADAPTER.validate_json(
        TypeAdapter(tuple[AnalysisAnswer, ...]).dump_json((answer,))
    )
    assert isinstance(expected_questions, list)
    assert isinstance(expected_answers, list)
    assert isinstance(expected_questions[0], dict)
    assert isinstance(expected_answers[0], dict)
    # Missing B metadata retains the historical wire shape of frozen proposals.
    assert expected_questions[0].pop("parent_question_id") is None
    assert expected_answers[0].pop("scope") is None
    assert expected_answers[0].pop("residual_question_id") is None
    assert expected_answers[0].pop("revision_audit") is None
    assert analysis_payload["questions"] == expected_questions
    assert analysis_payload["answers"] == expected_answers
    assert analysis_payload["risks"] == JSON_ADAPTER.validate_json(
        TypeAdapter(tuple[AnalysisRisk, ...]).dump_json((risk,))
    )
    pin_ids: set[UUID] = {pin.id for pin in context.model.sources}
    assert all(not item.pins for item in manifest.aliases)
    assert any(item.source_ids for item in manifest.aliases)
    assert all(set(item.source_ids).issubset(pin_ids) for item in manifest.aliases)


def test_other_cited_requirement_remains_a_typed_dependency_when_its_source_pin_is_shared() -> None:
    context: DesignContext
    _, _, context, _ = data_record()
    other: Requirement = replace(
        context.model.requirements[0], id=uuid4(), code="R-DEPENDENCY", revision=4
    )
    context = build_context(
        replace(context.model, requirements=(*context.model.requirements, other)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="data_flows",
    )
    response: DesignResponse = data_response(context)
    assert isinstance(response.result, DesignDataProposal)
    rationale: DesignClaim = DesignClaim(
        statement=response.result.rationale.statement,
        evidence=(
            *response.result.rationale.evidence,
            DesignCitation(ref=alias(context, other.id), quote="Load daily."),
        ),
    )
    operation: DataSetOperation = DataSetOperation.model_validate(
        response.result.operations[0].model_dump()
        | {"existing_ref": None, "name": "Dependent data"}
    )
    response = DesignResponse(
        result=DesignDataProposal.model_validate(
            response.result.model_dump() | {"rationale": rationale, "operations": [operation]}
        )
    )
    candidate: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    added: ArchitectureObject = next(
        item for item in candidate.candidate.objects if item.name == "Dependent data"
    )
    assert added.provenance.requirement_refs == tuple(
        sorted(
            (context.requirement_ref, EntityRevision(other.id, 4)), key=lambda item: str(item.id)
        )
    )
    assert added.provenance.source_ids == tuple(
        pin.id for pin in context.model.requirements[0].evidence
    )
    affected: tuple[SubjectRef, ...] = dependent_subjects(
        candidate.candidate, (SubjectRef(SubjectKind.REQUIREMENT, other.id, 4),)
    )
    assert SubjectRef(SubjectKind.OBJECT, added.id, 1) in affected
    assert SubjectRef(SubjectKind.DECISION, candidate.candidate.decisions[0].id, 1) in affected
