from uuid import UUID

from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    SourceContent,
    SourcePart,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    WorkspaceDocumentReader,
)
from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.evidence import CompleteEvidenceReference
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import (
    evidence_identity,
    source_pin_input_digest,
)
from solution_architect_ai.domain.documents import (
    DOCX_PARSER_VERSION,
    DocumentFragment,
    LocatorKind,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


def metadata_matches(pin: SourcePin, version: DocumentVersionView) -> bool:
    return (
        pin.document_id == version.file_id
        and pin.version_id == version.version_id
        and pin.sha256 == version.sha256
        and pin.media_type == version.mime_type
        and pin.size_bytes == version.size
        and pin.original_name == version.original_name
    )


def parser_version_supported(saved: StoredParse, version: DocumentVersionView | None) -> bool:
    if saved.document.parser_version == "documents-v1":
        return True
    return (
        saved.document.parser_version == DOCX_PARSER_VERSION
        and version is not None
        and version.mime_type
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        and (saved.document.file_id, saved.document.version_id, saved.document.sha256)
        == (version.file_id, version.version_id, version.sha256)
    )


def evidence_matches(
    pin: SourcePin, saved: StoredParse, version: DocumentVersionView | None = None
) -> bool:
    try:
        reference: CompleteEvidenceReference = pin.complete_evidence()
    except ValueError:
        return False
    fragment: DocumentFragment | None = next(
        (item for item in saved.document.fragments if item.fragment_id == pin.fragment_id), None
    )
    if fragment is None:
        return False
    return (
        parser_version_supported(saved, version)
        and pin.parser_version == saved.document.parser_version
        and pin.parse_digest == saved.digest
        and pin.locator == fragment.locator
        and (
            fragment.locator.kind != LocatorKind.LINES
            or fragment.locator.end <= len(saved.document.text.splitlines())
        )
        and _quote_matches(reference, fragment)
    )


def _quote_matches(reference: CompleteEvidenceReference, fragment: DocumentFragment) -> bool:
    context: ContextPart = ContextPart(
        "source-pin",
        (
            ContextFragment(
                reference.document.document_id,
                reference.document.version_id,
                reference.document.sha256,
                fragment.fragment_id,
                fragment.locator,
                fragment.text,
                0,
            ),
        ),
        (),
        0,
    )
    try:
        return (
            verify_evidence(
                Evidence(fragment_id=str(fragment.fragment_id), quote=reference.quote), context
            ).status
            == EvidenceStatus.VERIFIED
        )
    except ValidationError:
        return False


class SourcePinService:
    def __init__(self, document_service: WorkspaceDocumentReader) -> None:
        self.document_service: WorkspaceDocumentReader = document_service

    async def _pinned_version(
        self, version_id: UUID, workspace_id: UUID, task_id: UUID | None
    ) -> DocumentVersionView:
        version: DocumentVersionView = await self.document_service.get_version_in_workspace(
            version_id, workspace_id
        )
        if task_id is not None and version.task_id != task_id:
            raise Missing("document_version")
        return version

    async def read_pinned_parses(
        self, scope: RepositoryScope, pins: tuple[SourcePin, ...], *, task_id: UUID | None = None
    ) -> tuple[StoredParse, ...]:
        """Verify every claim, reproducing each immutable document version once."""
        metadata: dict[UUID, DocumentVersionView] = {}
        parses: dict[UUID, StoredParse] = {}
        pin: SourcePin
        for pin in pins:
            if pin.version_id not in metadata:
                metadata[pin.version_id] = await self._pinned_version(
                    pin.version_id, scope.workspace_id, task_id
                )
                parses[pin.version_id] = await self.document_service.get_parse_in_workspace(
                    pin.version_id, scope.workspace_id
                )
            if (
                not metadata_matches(pin, metadata[pin.version_id])
                or pin.id
                != evidence_identity(
                    pin.document_id,
                    pin.version_id,
                    pin.sha256,
                    pin.fragment_id,
                    pin.locator,
                    pin.quote,
                )
                or not evidence_matches(pin, parses[pin.version_id], metadata[pin.version_id])
            ):
                raise ArchitectureFailure(
                    "source_pin_unverifiable", "Pinned evidence cannot be verified"
                )
        return tuple(parses.values())

    async def verify_source_pins(
        self, scope: RepositoryScope, pins: tuple[SourcePin, ...]
    ) -> tuple[SourceVerification, ...]:
        results: list[SourceVerification] = []
        versions: dict[UUID, DocumentVersionView] = {}
        parses: dict[UUID, StoredParse | str] = {}
        for pin in pins:
            if pin.version_id not in versions:
                versions[pin.version_id] = await self.document_service.get_version_in_workspace(
                    pin.version_id, scope.workspace_id
                )
            results.append(await self._verify(scope, pin, versions[pin.version_id], parses))
        return tuple(results)

    async def verify_source_pin(self, scope: RepositoryScope, pin: SourcePin) -> SourceVerification:
        return (await self.verify_source_pins(scope, (pin,)))[0]

    async def _verify(
        self,
        scope: RepositoryScope,
        pin: SourcePin,
        version: DocumentVersionView,
        parses: dict[UUID, StoredParse | str],
    ) -> SourceVerification:
        reason: str | None = None
        if not metadata_matches(pin, version):
            reason = "source_metadata_mismatch"
        elif pin.id != evidence_identity(
            pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
        ):
            reason = "source_identity_mismatch"
        else:
            reason = await self._check_evidence(scope, pin, version, parses)
        return SourceVerification(
            source_id=pin.id,
            version_id=pin.version_id,
            result=CheckOutcome.PASSED if reason is None else CheckOutcome.VIOLATION,
            input_digest=source_pin_input_digest(pin),
            details=(
                "Original bytes, immutable metadata, saved parse and fragment evidence match"
                if reason is None
                else reason
            ),
            document_id=pin.document_id,
            fragment_id=pin.fragment_id,
            locator=pin.locator,
            reason=reason,
        )

    async def _check_evidence(
        self,
        scope: RepositoryScope,
        pin: SourcePin,
        version: DocumentVersionView,
        parses: dict[UUID, StoredParse | str],
    ) -> str | None:
        if pin.version_id not in parses:
            parses[pin.version_id] = await self._read_parse(scope, pin)
        saved: StoredParse | str = parses[pin.version_id]
        if isinstance(saved, str):
            return saved
        return None if evidence_matches(pin, saved, version) else "source_evidence_mismatch"

    async def _read_parse(self, scope: RepositoryScope, pin: SourcePin) -> StoredParse | str:
        try:
            return await self.document_service.get_parse_in_workspace(
                pin.version_id, scope.workspace_id
            )
        except DocumentFailure as error:
            if error.code == DocumentErrorCode.STORAGE_UNAVAILABLE:
                raise
            return error.code.value
        except Missing:
            return "source_parse_missing"

    async def read_pinned_source(
        self, scope: RepositoryScope, pin: SourcePin, part: SourcePart
    ) -> DocumentVersionView | StoredParse | SourceContent:
        if not (await self.verify_source_pin(scope, pin)).verified:
            raise ArchitectureFailure(
                "source_pin_unverifiable", "Pinned evidence cannot be verified"
            )
        metadata: DocumentVersionView = await self.document_service.get_version_in_workspace(
            pin.version_id, scope.workspace_id
        )
        if part == "metadata":
            return metadata
        if part == "parsed":
            return await self.document_service.get_parse_in_workspace(
                pin.version_id, scope.workspace_id
            )
        content: bytes = await self.document_service.read_in_workspace(
            pin.version_id, scope.workspace_id
        )
        return SourceContent(metadata, content)
