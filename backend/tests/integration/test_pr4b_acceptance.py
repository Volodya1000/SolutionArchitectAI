from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from backend.test_helpers.architecture_resources import publication_resources
from backend.test_helpers.publication_catalogue import changed_catalogue, publication_catalogue
from backend.test_helpers.reporting_model import reporting_model_server
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import Requirement

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_a_b_task_isolation_and_exact_history_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace: UUID | None = bootstrap().local_actor.workspace_id
    assert workspace is not None
    seed: ArchitectureModel = publication_catalogue(workspace)
    async with (
        publication_resources(tmp_path, monkeypatch, seed=seed) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        created: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Independent task"},
        )
        assert created.status_code == 201, created.text
        second_task: str = created.json()["task_id"]
        assert created.json()["base_main_sha"] == resources.binding.base_main_sha
        assert resources.binding.head_sha is not None
        await resources.save_model(seed, 0)
        first: PublicationResult = await resources.publish(
            PublishDraft(
                operation_id=uuid4(),
                draft_version=1,
                expected_head=resources.binding.head_sha,
                reason="First task publication",
            )
        )
        old_model: ArchitectureModel = (
            await resources.repository.read_revision(resources.scope, first.commit_sha)
        ).model
        await resources.save_model(changed_catalogue(old_model), 1)
        second: PublicationResult = await resources.publish(
            PublishDraft(
                operation_id=uuid4(),
                draft_version=2,
                expected_head=first.commit_sha,
                reason="Rename object, relation and move one view node",
            )
        )
        base: str = f"/api/tasks/{resources.binding.task_id}/architecture"
        response: httpx.Response = await client.get(
            f"{base}/diff", params={"from": first.commit_sha, "to": second.commit_sha}
        )
        assert response.status_code == 200, response.text
        git_names: bytes = (
            await resources.repository.commands.run(
                resources.scope.repository_id,
                ("diff", "--name-only", first.commit_sha, second.commit_sha),
            )
        ).stdout
        assert {item["path"] for item in response.json()["files"]} == set(
            git_names.decode().splitlines()
        )
        assert {item["collection"] for item in response.json()["entities"]} >= {
            "objects",
            "relationships",
            "views",
        }
        assert (
            await resources.repository.read_head(resources.scope, "refs/heads/main")
            == resources.binding.base_main_sha
        )
        assert (
            await resources.repository.read_head(resources.scope, created.json()["branch_ref"])
            == resources.binding.base_main_sha
        )
        assert (
            await client.get(f"/api/tasks/{second_task}/architecture/revisions/{first.commit_sha}")
        ).status_code == 404
        assert (
            await resources.repository.read_revision(resources.scope, first.commit_sha)
        ).model == old_model
        assert (
            await resources.repository.read_revision(resources.scope, second.commit_sha)
        ).model.views[1] == old_model.views[1]
        await resources.repository.commands.run(resources.scope.repository_id, ("fsck", "--full"))


def explicit_fact(model: ArchitectureModel) -> ArchitectureObject:
    requirement: Requirement = next(item for item in model.requirements if item.code == "R-01")
    fact: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "Sales data context",
        ObjectKind.DATA,
        Provenance(
            "source_fact",
            "Architect",
            source_ids=(requirement.evidence[0].id,),
            requirement_refs=(EntityRevision(requirement.id, requirement.revision),),
        ),
    )
    assert fact.id != requirement.id
    return fact


async def assert_artifact_envelopes(client: httpx.AsyncClient, base: str, sha: str) -> None:
    artifacts: list[httpx.Response] = [
        await client.get(f"{base}/revisions/{sha}/artifacts/{kind}")
        for kind in ("A-01", "A-06", "A-07")
    ]
    assert all(result.status_code == 200 for result in artifacts)
    assert all(result.json()["revision"] == artifacts[0].json()["revision"] for result in artifacts)
    assert all(
        result.json()["model"]["check_report"]["method"] == "not_run" for result in artifacts
    )


async def test_c_full_brd_initial_snapshot_and_explicit_fact_keep_distinct_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint: str
    async with reporting_model_server() as endpoint:
        monkeypatch.setenv("SAA_LLM__BASE_URL", endpoint)
        monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
        monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "16384")
        monkeypatch.setenv("SAA_LLM__APPROXIMATE_CHARS_PER_TOKEN", "1")
        monkeypatch.setenv("SAA_LLM__RETRY__MAX_TOTAL_REQUESTS", "128")
        async with (
            publication_resources(tmp_path, monkeypatch) as resources,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
            ) as client,
        ):
            version: DocumentVersionView
            extraction: ExtractionView
            version, extraction = await complete_reporting_analysis(client)
            draft_url: str = f"/api/tasks/{resources.binding.task_id}/architecture-draft"
            imported: httpx.Response = await client.post(
                f"{draft_url}/import-analysis",
                json={
                    "operation_id": str(uuid4()),
                    "expected_version": 0,
                    "run_id": str(extraction.id),
                    "expected_cycle": 0,
                    "expected_resume_version": 0,
                },
            )
            assert imported.status_code == 200, imported.text
            draft: DraftView = DraftView.model_validate_json(imported.content)
            assert draft.model is not None
            assert {record.id for record in draft.model.requirements} == {
                record.id for record in extraction.requirements
            }
            assert len(draft.model.requirements) == 11
            assert draft.model.objects == ()
            assert {
                pin.version_id for record in draft.model.requirements for pin in record.evidence
            } == {version.version_id}
            assert resources.binding.head_sha is not None
            first: PublicationResult = await resources.publish(
                PublishDraft(
                    operation_id=uuid4(),
                    draft_version=1,
                    expected_head=resources.binding.head_sha,
                    reason="Publish the accepted initial analysis",
                )
            )
            await resources.save_model(
                replace(draft.model, objects=(explicit_fact(draft.model),)), 1
            )
            second: PublicationResult = await resources.publish(
                PublishDraft(
                    operation_id=uuid4(),
                    draft_version=2,
                    expected_head=first.commit_sha,
                    reason="Explicitly add a source fact with its own identity",
                )
            )
            base: str = f"/api/tasks/{resources.binding.task_id}/architecture"
            await assert_artifact_envelopes(client, base, first.commit_sha)
            await assert_artifact_envelopes(client, base, second.commit_sha)
            initial: httpx.Response = await client.get(
                f"{base}/analyses/{extraction.id}/artifacts/A-01"
            )
            assert initial.json()["revision"]["kind"] == "draft"
            assert initial.json()["revision"]["draft_version"] == 1
            assert initial.json()["model"]["objects"] == []
            assert [entry["commit_sha"] for entry in initial.json()["publications"]] == [
                first.commit_sha
            ]
