from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from typing import Final
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid5

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StorageUnavailable
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.analysis import AnalysisQuestion, AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    DecisionStatus,
    ObjectKind,
    Source,
    TaskArchitectureScope,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

HEAD: Final[str] = "a" * 40
MAIN: Final[str] = "b" * 40
NOW: Final[datetime] = datetime(2026, 12, 1, tzinfo=UTC)
BINDING: Final[TaskBinding] = TaskBinding(
    UUID(int=1),
    UUID(int=2),
    UUID(int=3),
    UUID(int=4),
    f"refs/heads/task/{UUID(int=1)}",
    MAIN,
    HEAD,
    TaskGitState.READY,
)
SELECTED: Final[EntityRevision] = EntityRevision(UUID(int=5), 1)
VIEW_ID: Final[UUID] = UUID(int=6)


class ReadContext:
    def __init__(self, store: ArchitectureStore) -> None:
        self.store: ArchitectureStore = store
        self.open_count: int = 0
        self.active_count: int = 0

    @asynccontextmanager
    async def open(self) -> AsyncIterator[ArchitectureStore]:
        self.open_count += 1
        self.active_count += 1
        try:
            yield self.store
        finally:
            self.active_count -= 1


@dataclass(frozen=True)
class SourceFixture:
    pin: SourcePin
    version: DocumentVersionView
    saved: StoredParse


def source(number: int, text: str) -> SourceFixture:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    fragment: DocumentFragment = DocumentFragment(UUID(int=number + 20), text, locator)
    document: ParsedDocument = ParsedDocument(
        UUID(int=number),
        UUID(int=number + 10),
        sha256(text.encode()).hexdigest(),
        "documents-v1",
        text,
        (fragment,),
    )
    version: DocumentVersionView = DocumentVersionView(
        file_id=document.file_id,
        version_id=document.version_id,
        task_id=BINDING.task_id,
        sha256=document.sha256,
        mime_type="text/plain",
        size=len(text.encode()),
        original_name=f"source-{number}.txt",
        uploaded_at=NOW,
        storage_key="private/storage/key",
    )
    pin: SourcePin = SourcePin(
        evidence_identity(
            document.file_id,
            document.version_id,
            document.sha256,
            fragment.fragment_id,
            locator,
            text,
        ),
        document.file_id,
        document.version_id,
        document.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        fragment_id=fragment.fragment_id,
        locator=locator,
        quote=text,
        parser_version="documents-v1",
        parse_digest="c" * 64,
        evidence_status=EvidenceStatus.VERIFIED,
    )
    return SourceFixture(pin, version, StoredParse(document=document, digest="c" * 64))


def stub_documents(context: ReadContext, records: tuple[SourceFixture, ...]) -> Mock:
    documents: Mock = Mock(spec=DocumentService)
    versions: dict[UUID, DocumentVersionView] = {
        record.version.version_id: record.version for record in records
    }
    parses: dict[UUID, StoredParse] = {
        record.saved.document.version_id: record.saved for record in records
    }

    async def get_version(version_id: UUID, workspace_id: UUID) -> DocumentVersionView:
        assert workspace_id == BINDING.workspace_id
        return versions[version_id]

    async def get_parse(version_id: UUID, workspace_id: UUID) -> StoredParse:
        assert workspace_id == BINDING.workspace_id
        assert context.active_count == 0
        return parses[version_id]

    documents.get_version_in_workspace = AsyncMock(side_effect=get_version)
    documents.get_parse_in_workspace = AsyncMock(side_effect=get_parse)
    return documents


def revision(
    model: ArchitectureModel, *, version: int = 5, base: str | None = HEAD
) -> DraftRevision:
    canonical: str = JsonArchitectureCodec().encode(model)
    return DraftRevision(
        BINDING.task_id,
        version,
        version,
        canonical,
        canonical,
        validate_model(model),
        UUID(int=99),
        "Architect",
        NOW,
        base,
    )


@dataclass
class PreflightFixture:
    store: Mock
    repository: Mock
    documents: Mock
    context: ReadContext
    preflight: ProposalPreflight
    model: ArchitectureModel
    status: TaskArchitectureStatus

    def set_current(self, model: ArchitectureModel, *, base: str | None = HEAD) -> None:
        self.model = model
        self.store.current.return_value = revision(model, base=base)
        self.set_status(replace(self.status, draft_base=base))

    def set_status(self, status: TaskArchitectureStatus) -> None:
        self.status = status
        self.store.publication.architecture_status.return_value = status

    def freeze_current(self) -> None:
        self.store.analysis_revision.return_value = revision(self.model, version=1)

    def assert_read_only(self) -> None:
        self.store.append.assert_not_called()
        self.store.register_model_revisions.assert_not_called()
        self.store.register_requirement_revision.assert_not_called()
        self.store.register_rule_revision.assert_not_called()
        self.store.append_analysis_snapshot.assert_not_called()
        self.store.reserve_sources.assert_not_called()
        self.store.finalize_source_pins.assert_not_called()
        self.repository.write_objects.assert_not_called()
        self.repository.publish_ref.assert_not_called()
        self.documents.get_parsed_document.assert_not_called()


@pytest.fixture(name="preflight")
def preflight_fixture() -> PreflightFixture:
    records: tuple[SourceFixture, ...] = (
        source(100, "Load daily sales."),
        source(200, "Separate loading from user queries."),
        source(300, "Loader handles daily loading."),
    )
    requirement_pin: SourcePin = records[0].pin
    rule_pin: SourcePin = records[1].pin
    catalogue_pin: SourcePin = records[2].pin
    requirement: Requirement = Requirement(
        SELECTED.id,
        SELECTED.revision,
        "R-10",
        RequirementCategory.FUNCTIONAL,
        "Load daily sales.",
        "Load daily sales.",
        "needs_review",
        (requirement_pin,),
    )
    model: ArchitectureModel = ArchitectureModel(
        BINDING.workspace_id,
        "Reporting",
        objects=(
            ArchitectureObject(
                UUID(int=7),
                "Loader",
                ObjectKind.COMPONENT,
                Provenance("manual", "Architect", (catalogue_pin.id,)),
            ),
        ),
        sources=(requirement_pin, rule_pin, catalogue_pin),
        folders=(ViewFolder(UUID(int=8), "Logical"),),
        views=(View(VIEW_ID, "Components", UUID(int=8), "logical"),),
        tree_order=(UUID(int=8), VIEW_ID),
        requirements=(requirement,),
        rules=(
            ArchitectureRule(
                UUID(int=9),
                1,
                "ARCH-10",
                "Separate roles",
                "Separate roles",
                True,
                evidence=(rule_pin,),
            ),
        ),
        scope=TaskArchitectureScope(BINDING.task_id, "Reporting task"),
        analysis=AnalysisSnapshot(
            UUID(int=10), 2, 4, "d" * 64, (SELECTED,), sources=(requirement_pin,), completed_at=NOW
        ),
    )
    store: Mock = Mock(spec=ArchitectureStore)
    store.current = AsyncMock(return_value=revision(model))
    store.analysis_revision = AsyncMock(return_value=revision(model, version=1))
    store.validate_registered_revisions = AsyncMock(return_value=())
    status: TaskArchitectureStatus = TaskArchitectureStatus(BINDING, None, None, None, 5, HEAD, ())
    store.publication = Mock()
    store.publication.architecture_status = AsyncMock(return_value=status)
    context: ReadContext = ReadContext(store)
    documents: Mock = stub_documents(context, records)
    sources: SourcePinService = SourcePinService(documents)
    repository: Mock = Mock(spec=ArchitectureRepository)
    repository.read_head = AsyncMock(return_value=HEAD)
    task: ArchitectureTaskContext[ArchitectureProposalReader] = ArchitectureTaskContext(
        BINDING, ActorContext.local(BINDING.task_id), context
    )
    return PreflightFixture(
        store,
        repository,
        documents,
        context,
        ProposalPreflight(task, JsonArchitectureCodec(), repository, sources),
        model,
        status,
    )


@pytest.mark.anyio
async def test_current_imported_needs_review_requirement_is_verified_without_writes(
    preflight: PreflightFixture,
) -> None:
    canonical: str = JsonArchitectureCodec().encode(preflight.model)
    base: VerifiedProposalBase = await preflight.preflight.load(
        5, sha256(canonical.encode()).hexdigest(), SELECTED, VIEW_ID
    )
    assert base.pins.version == 5
    assert base.pins.digest == sha256(canonical.encode()).hexdigest()
    assert base.pins.literal_base_head == HEAD
    assert base.pins.effective_base_head == HEAD
    assert base.pins.recorded_head == HEAD
    assert base.pins.observed_head == HEAD
    assert base.pins.base_main_sha == MAIN
    assert base.pins.requirement_refs == (SELECTED,)
    assert base.model.requirements[0].status == "needs_review"
    preflight.store.analysis_revision.assert_awaited_once_with(BINDING.task_id, UUID(int=10), 2)
    assert preflight.documents.get_parse_in_workspace.await_count == 3
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_published_current_version_uses_published_head_and_preserves_literal_parent(
    preflight: PreflightFixture,
) -> None:
    old_parent: str = "e" * 40
    preflight.set_current(preflight.model, base=old_parent)
    preflight.set_status(replace(preflight.status, published_draft_version=5, published_head=HEAD))
    base: VerifiedProposalBase = await preflight.preflight.load(requirement_ref=SELECTED)
    assert base.pins.literal_base_head == old_parent
    assert base.pins.effective_base_head == HEAD
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize("condition", ["missing", "invalid", "unrestorable", "workspace", "task"])
async def test_current_draft_is_required_and_never_falls_back_to_last_valid(
    preflight: PreflightFixture,
    condition: str,
) -> None:
    expected: str = "proposal_draft_invalid"
    if condition == "missing":
        preflight.store.current.return_value = None
        expected = "proposal_draft_missing"
    elif condition == "invalid":
        preflight.store.current.return_value = replace(
            revision(preflight.model),
            validation=ValidationResult(
                (ValidationIssue("broken", None, "objects", "Invalid current draft"),)
            ),
            last_valid_version=4,
        )
    elif condition == "unrestorable":
        preflight.store.current.return_value = replace(
            revision(preflight.model),
            canonical_json=None,
            raw_json="{broken}",
            last_valid_version=4,
        )
    elif condition == "workspace":
        preflight.set_current(replace(preflight.model, workspace_id=UUID(int=999)))
    else:
        preflight.set_current(
            replace(preflight.model, scope=TaskArchitectureScope(UUID(int=999), "Foreign"))
        )
        expected = "proposal_scope_mismatch"
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == expected
    preflight.store.revision.assert_not_called()
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize("condition", ["version", "digest", "racing_status"])
async def test_changed_expected_draft_is_rejected_before_reading_evidence(
    preflight: PreflightFixture,
    condition: str,
) -> None:
    if condition == "racing_status":
        preflight.set_status(replace(preflight.status, draft_version=4))
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(
            expected_version=4 if condition == "version" else 5,
            expected_digest="f" * 64 if condition == "digest" else None,
        )
    assert caught.value.code == "draft_version_conflict"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        ("pending", "proposal_base_pending"),
        ("reconciliation", "proposal_base_unavailable"),
        ("null_base", "draft_base_conflict"),
        ("stale_base", "draft_base_conflict"),
        ("head_moved", "git_head_conflict"),
        ("null_main", "proposal_base_unavailable"),
        ("published_without_head", "draft_base_conflict"),
        ("scope", "proposal_scope_mismatch"),
    ],
)
async def test_unsafe_task_base_blocks_generation_inputs(
    preflight: PreflightFixture,
    condition: str,
    expected: str,
) -> None:
    bases: dict[str, str | None] = {"null_base": None, "stale_base": "f" * 40}
    if condition in bases:
        preflight.set_current(preflight.model, base=bases[condition])
    status: TaskArchitectureStatus = preflight.status
    statuses: dict[str, TaskArchitectureStatus] = {
        "pending": replace(status, pending_operations=(UUID(int=999),)),
        "reconciliation": replace(
            status, binding=replace(BINDING, git_state=TaskGitState.RECONCILIATION_REQUIRED)
        ),
        "null_main": replace(
            status,
            binding=replace(
                BINDING, base_main_sha=None, git_state=TaskGitState.RECONCILIATION_REQUIRED
            ),
        ),
        "published_without_head": replace(status, published_draft_version=5),
        "scope": replace(status, binding=replace(BINDING, repository_id=UUID(int=999))),
    }
    preflight.set_status(statuses.get(condition, status))
    preflight.repository.read_head.return_value = "f" * 40 if condition == "head_moved" else HEAD
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == expected
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "condition", ["no_binding", "digest", "resume", "cycle", "run", "questions", "unfinished"]
)
async def test_analysis_json_requires_real_immutable_binding_and_exact_snapshot(
    preflight: PreflightFixture,
    condition: str,
) -> None:
    analysis: AnalysisSnapshot | None = preflight.model.analysis
    assert analysis is not None
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=12),
        "gap",
        1,
        "Who owns it?",
        "Basis",
        "Responsibility",
        False,
        (SELECTED.id,),
        (),
    )
    changed: dict[str, AnalysisSnapshot] = {
        "digest": replace(analysis, digest="f" * 64),
        "resume": replace(analysis, resume_version=99),
        "cycle": replace(analysis, cycle=99),
        "run": replace(analysis, run_id=UUID(int=999)),
        "questions": replace(analysis, questions=(question,)),
        "unfinished": replace(analysis, completed_at=None),
    }
    if condition == "no_binding":
        preflight.store.analysis_revision.side_effect = Missing("private imported ID")
    else:
        preflight.set_current(replace(preflight.model, analysis=changed[condition]))
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == "proposal_analysis_invalid"
    assert "private" not in str(caught.value)
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize("condition", ["text", "evidence", "unselected", "revision"])
async def test_requirement_selection_preserves_frozen_content_evidence_and_membership(
    preflight: PreflightFixture,
    condition: str,
) -> None:
    requirement: Requirement = preflight.model.requirements[0]
    selected: EntityRevision = SELECTED
    if condition == "text":
        preflight.set_current(
            replace(
                preflight.model,
                requirements=(replace(requirement, normalized_text="Other responsibility"),),
            )
        )
    elif condition == "evidence":
        preflight.set_current(
            replace(
                preflight.model,
                requirements=(replace(requirement, evidence=preflight.model.rules[0].evidence),),
            )
        )
    elif condition == "unselected":
        unrelated: Requirement = replace(requirement, id=UUID(int=999))
        preflight.set_current(replace(preflight.model, requirements=(requirement, unrelated)))
        selected = EntityRevision(unrelated.id, 1)
    else:
        selected = EntityRevision(SELECTED.id, 2)
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=selected)
    assert caught.value.code == "proposal_requirement_conflict"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_registry_is_validated_read_only_before_evidence(preflight: PreflightFixture) -> None:
    preflight.store.validate_registered_revisions.return_value = (
        ValidationIssue("missing_revision", SELECTED.id, "revision", "Unregistered revision"),
    )
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == "proposal_revision_conflict"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize("linked", [True, False])
async def test_open_question_blocks_only_directly_linked_selected_requirement(
    preflight: PreflightFixture,
    linked: bool,
) -> None:
    selected: Requirement = preflight.model.requirements[0]
    other: Requirement = replace(selected, id=UUID(int=90))
    analysis: AnalysisSnapshot | None = preflight.model.analysis
    assert analysis is not None
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=12),
        "gap",
        1,
        "Which component owns loading?",
        "Missing fact",
        "Responsibility",
        False,
        (SELECTED.id if linked else other.id,),
        (),
    )
    preflight.set_current(
        replace(
            preflight.model,
            requirements=(selected, other),
            analysis=replace(
                analysis,
                requirement_refs=(SELECTED, EntityRevision(other.id, 1)),
                questions=(question,),
            ),
        )
    )
    preflight.freeze_current()
    if linked:
        with pytest.raises(ArchitectureFailure) as caught:
            await preflight.preflight.load(requirement_ref=SELECTED)
        assert caught.value.code == "proposal_question_open"
        preflight.documents.get_parse_in_workspace.assert_not_called()
    else:
        base: VerifiedProposalBase = await preflight.preflight.load(requirement_ref=SELECTED)
        assert base.pins.requirement_refs == (SELECTED, EntityRevision(other.id, 1))
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize("evidence_status", ["missing", "unverified"])
async def test_unsupported_unrelated_requirement_does_not_block_selected_verified_basis(
    preflight: PreflightFixture,
    evidence_status: str,
) -> None:
    selected: Requirement = preflight.model.requirements[0]
    other: Requirement = replace(
        selected,
        id=UUID(int=90),
        category=RequirementCategory.GAP,
        evidence=()
        if evidence_status == "missing"
        else (replace(selected.evidence[0], evidence_status=EvidenceStatus.UNVERIFIED),),
    )
    analysis: AnalysisSnapshot | None = preflight.model.analysis
    assert analysis is not None
    preflight.set_current(
        replace(
            preflight.model,
            requirements=(selected, other),
            analysis=replace(analysis, requirement_refs=(SELECTED, EntityRevision(other.id, 1))),
        )
    )
    preflight.freeze_current()
    base: VerifiedProposalBase = await preflight.preflight.load(requirement_ref=SELECTED)
    assert base.pins.requirement_refs == (SELECTED, EntityRevision(other.id, 1))
    assert preflight.documents.get_parse_in_workspace.await_count == 3
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_loading_choices_keeps_requirement_without_support_for_caller_to_disclose(
    preflight: PreflightFixture,
) -> None:
    requirement: Requirement = replace(preflight.model.requirements[0], evidence=())
    preflight.set_current(replace(preflight.model, requirements=(requirement,)))
    preflight.freeze_current()
    base: VerifiedProposalBase = await preflight.preflight.load()
    assert base.pins.requirement_refs == (SELECTED,)
    assert base.model.requirements[0].evidence == ()
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_unresolved_mandatory_conflict_blocks_even_an_answered_question(
    preflight: PreflightFixture,
) -> None:
    analysis: AnalysisSnapshot | None = preflight.model.analysis
    assert analysis is not None
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=12),
        "gap",
        1,
        "Can loading be combined?",
        "Conflicting mandatory rule",
        "Responsibility",
        False,
        (SELECTED.id,),
        (),
        status="answered",
        mandatory_conflict="Loading must be independent",
        mandatory_conflict_resolved=False,
    )
    preflight.set_current(
        replace(preflight.model, analysis=replace(analysis, questions=(question,)))
    )
    preflight.freeze_current()
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == "proposal_rule_conflict"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_unrelated_legacy_decision_remains_available_as_historical_context(
    preflight: PreflightFixture,
) -> None:
    legacy: Source = Source(
        UUID(int=50),
        "legacy-document",
        "legacy-version",
        "f" * 64,
        "historical/path",
        "Historical decision",
    )
    decision: Decision = Decision(
        UUID(int=51),
        "Keep the old boundary",
        "Another boundary",
        Provenance("manual", "Architect", source_ids=(legacy.id,)),
        status=DecisionStatus.ACCEPTED,
    )
    preflight.set_current(
        replace(preflight.model, sources=(*preflight.model.sources, legacy), decisions=(decision,))
    )
    base: VerifiedProposalBase = await preflight.preflight.load(requirement_ref=SELECTED)
    assert base.model.decisions == (decision,)
    assert preflight.documents.get_parse_in_workspace.await_count == 3
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_legacy_source_cannot_be_used_as_a_verified_catalogue_fact(
    preflight: PreflightFixture,
) -> None:
    legacy: Source = Source(
        UUID(int=50),
        "legacy-document",
        "legacy-version",
        "f" * 64,
        "historical/path",
        "Historical object",
    )
    architecture_object: ArchitectureObject = replace(
        preflight.model.objects[0], provenance=Provenance("source_fact", "Architect", (legacy.id,))
    )
    model: ArchitectureModel = replace(
        preflight.model, sources=(*preflight.model.sources, legacy), objects=(architecture_object,)
    )
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.verify(model)
    assert caught.value.code == "source_pin_unverifiable"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize("view_id", [UUID(int=999), VIEW_ID])
async def test_selected_view_must_exist_and_have_a_name(
    preflight: PreflightFixture,
    view_id: UUID,
) -> None:
    if view_id == VIEW_ID:
        preflight.set_current(
            replace(preflight.model, views=(replace(preflight.model.views[0], name=" "),))
        )
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED, view_id=view_id)
    assert caught.value.code == (
        "proposal_draft_invalid" if view_id == VIEW_ID else "proposal_view_unavailable"
    )
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_stale_accepted_assignment_requires_separate_review_before_evidence(
    preflight: PreflightFixture,
) -> None:
    requirement: Requirement = replace(preflight.model.requirements[0], revision=2)
    analysis: AnalysisSnapshot | None = preflight.model.analysis
    assert analysis is not None
    selected: EntityRevision = EntityRevision(requirement.id, 2)
    decision: Decision = Decision(
        uuid5(BINDING.task_id, f"component-responsibility/v1/{requirement.id}"),
        "Loader owns loading",
        "User service",
        Provenance("manual", "Architect"),
        status=DecisionStatus.ACCEPTED,
        requirement_refs=(SELECTED,),
    )
    preflight.set_current(
        replace(
            preflight.model,
            requirements=(requirement,),
            decisions=(decision,),
            analysis=replace(analysis, requirement_refs=(selected,)),
        )
    )
    preflight.freeze_current()
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=selected)
    assert caught.value.code == "proposal_decision_conflict"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "condition", ["unverified", "missing_requirement", "missing_rule", "catalogue_mismatch"]
)
async def test_required_evidence_is_checked_in_its_own_context(
    preflight: PreflightFixture,
    condition: str,
) -> None:
    requirement: Requirement = preflight.model.requirements[0]
    if condition == "unverified":
        requirement = replace(
            requirement,
            evidence=(replace(requirement.evidence[0], evidence_status=EvidenceStatus.UNVERIFIED),),
        )
        preflight.set_current(replace(preflight.model, requirements=(requirement,)))
        preflight.freeze_current()
    elif condition == "missing_requirement":
        preflight.set_current(
            replace(preflight.model, requirements=(replace(requirement, evidence=()),))
        )
        preflight.freeze_current()
    elif condition == "missing_rule":
        preflight.set_current(
            replace(preflight.model, rules=(replace(preflight.model.rules[0], evidence=()),))
        )
    else:
        # Domain validates origin/quote but optional display metadata must also
        # designate the catalogue record consumed by SourcePinService.
        requirement = replace(
            requirement,
            evidence=(replace(requirement.evidence[0], original_name="other-name.txt"),),
        )
        preflight.set_current(replace(preflight.model, requirements=(requirement,)))
        preflight.freeze_current()
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == "source_pin_unverifiable"
    preflight.documents.get_parse_in_workspace.assert_not_called()
    preflight.assert_read_only()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        Missing("secret document"),
        PermissionDenied("secret document"),
        DocumentFailure(DocumentErrorCode.CORRUPT_FILE),
        DocumentFailure(DocumentErrorCode.CORRUPT_PARSE),
        StorageUnavailable("/secret/path"),
        OSError("/secret/path"),
        TimeoutError("/secret/path"),
    ],
)
async def test_missing_corrupt_forbidden_and_unavailable_bytes_return_safe_failure(
    preflight: PreflightFixture,
    error: Exception,
) -> None:
    preflight.documents.get_parse_in_workspace.side_effect = error
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.load(requirement_ref=SELECTED)
    assert caught.value.code == "source_pin_unverifiable"
    assert "secret" not in str(caught.value)
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_reading_saved_proposal_reverifies_sources_after_they_disappear(
    preflight: PreflightFixture,
) -> None:
    base: VerifiedProposalBase = await preflight.preflight.load(requirement_ref=SELECTED)
    preflight.documents.get_parse_in_workspace.side_effect = DocumentFailure(
        DocumentErrorCode.MISSING_FILE
    )
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.verify(base.model)
    assert caught.value.code == "source_pin_unverifiable"
    assert preflight.documents.get_parse_in_workspace.await_count == 6
    preflight.assert_read_only()


@pytest.mark.anyio
async def test_reading_saved_proposal_cannot_resolve_a_foreign_task_scope(
    preflight: PreflightFixture,
) -> None:
    with pytest.raises(ArchitectureFailure) as caught:
        await preflight.preflight.verify(replace(preflight.model, workspace_id=UUID(int=999)))
    assert caught.value.code == "proposal_scope_mismatch"
    preflight.documents.get_version_in_workspace.assert_not_called()
    preflight.assert_read_only()
