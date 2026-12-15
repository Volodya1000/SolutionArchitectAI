from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.diagram_models import DiagramSource
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO


class QuestionSubject(DTO):
    kind: Literal["question"]
    run_id: UUID
    question_id: UUID
    revision: Annotated[int, Field(ge=1)]


class AssumptionSubject(DTO):
    kind: Literal["assumption"]
    run_id: UUID
    decision_id: UUID
    revision: Annotated[int, Field(ge=1)]


class RequirementSubject(DTO):
    kind: Literal["requirement"]
    run_id: UUID
    requirement_id: UUID


class SourceSubject(DTO):
    kind: Literal["source"]
    version_id: UUID
    fragment_id: UUID
    analysis_id: UUID | None = None


class DecisionSubject(DTO):
    kind: Literal["decision"]
    decision_id: UUID
    version: Annotated[int, Field(ge=1)]


class ModelDataSubject(DTO):
    kind: Literal["model_data"]
    source: DiagramSource
    subject_id: UUID
    view_id: UUID
    design_scope: Literal["data_flows", "interactions"] = "data_flows"


type DiscussionSubject = Annotated[
    QuestionSubject
    | AssumptionSubject
    | RequirementSubject
    | SourceSubject
    | DecisionSubject
    | ModelDataSubject,
    Field(discriminator="kind"),
]


class CreateDiscussion(DTO):
    operation_id: UUID
    subject: DiscussionSubject


class DiscussionView(ImmutableDTO):
    chat_id: UUID
    kind: Literal["question", "assumption", "requirement", "source", "decision", "model_data"]
    title: str
    analysis_id: UUID | None
    requirement_id: UUID | None
    version_id: UUID | None
    fragment_id: UUID | None
    version_ids: tuple[UUID, ...]
    history_id: UUID | None
    backlink: str

    question: QuestionSubject | None = None
    assumption: AssumptionSubject | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    decision_id: UUID | None = None
    draft_version: int | None = None
    model_source: DiagramSource | None = None
    model_subject_id: UUID | None = None
    model_view_id: UUID | None = None
    model_design_scope: Literal["data_flows", "interactions"] | None = None

    @property
    def subject(self) -> DiscussionSubject:
        if self.kind != "question" and self.question is not None:
            raise ValueError("Unexpected question")
        match self.kind:
            case "assumption":
                return self._assumption_subject()
            case "question":
                return self._question_subject()
            case "requirement":
                return self._requirement_subject()
            case "source":
                return self._source_subject()
            case "decision":
                return self._decision_subject()
            case "model_data":
                return self._model_subject()

    def _assumption_subject(self) -> AssumptionSubject:
        if self.assumption is None or self.analysis_id != self.assumption.run_id:
            raise ValueError("Missing pinned assumption")
        return self.assumption

    def _question_subject(self) -> QuestionSubject:
        if (
            self.question is None
            or self.analysis_id != self.question.run_id
            or self.history_id is None
        ):
            raise ValueError("Missing pinned question")
        return self.question

    def _requirement_subject(self) -> RequirementSubject:
        if self.analysis_id is None or self.requirement_id is None:
            raise ValueError("Requirement discussion requires an analysis and requirement")
        return RequirementSubject(
            kind="requirement", run_id=self.analysis_id, requirement_id=self.requirement_id
        )

    def _source_subject(self) -> SourceSubject:
        if self.version_id is None or self.fragment_id is None:
            raise ValueError("Source discussion requires a version and fragment")
        return SourceSubject(
            kind="source",
            version_id=self.version_id,
            fragment_id=self.fragment_id,
            analysis_id=self.analysis_id,
        )

    def _decision_subject(self) -> DecisionSubject:
        if self.decision_id is None or self.draft_version is None:
            raise ValueError("Decision discussion requires a decision and version")
        return DecisionSubject(
            kind="decision", decision_id=self.decision_id, version=self.draft_version
        )

    def _model_subject(self) -> ModelDataSubject:
        if (
            self.model_source is None
            or self.model_subject_id is None
            or self.model_view_id is None
            or self.model_design_scope is None
        ):
            raise ValueError("Model discussion requires its complete model subject")
        return ModelDataSubject(
            kind="model_data",
            source=self.model_source,
            subject_id=self.model_subject_id,
            view_id=self.model_view_id,
            design_scope=self.model_design_scope,
        )

    def _validate_analysis_identifiers(self) -> None:
        if self.kind not in {"question", "assumption", "requirement", "source"} and any(
            value is not None
            for value in (
                self.analysis_id,
                self.requirement_id,
                self.version_id,
                self.fragment_id,
                self.history_id,
            )
        ):
            raise ValueError("Discussion contains identifiers from another subject")

    @model_validator(mode="after")
    def validate_subject(self) -> Self:
        _subject: DiscussionSubject = self.subject
        if (self.kind == "assumption") != (self.assumption is not None):
            raise ValueError("Unexpected assumption subject")
        self._validate_analysis_identifiers()
        if self.kind != "decision" and self.decision_id is not None:
            raise ValueError("Only a decision discussion can identify a decision")
        if self.kind != "model_data" and any(
            value is not None
            for value in (
                self.model_source,
                self.model_subject_id,
                self.model_view_id,
                self.model_design_scope,
            )
        ):
            raise ValueError("Only a model discussion can identify model data")
        if self.version_id is not None and self.version_id not in self.version_ids:
            raise ValueError("Discussion source version is absent from its version list")
        return self
