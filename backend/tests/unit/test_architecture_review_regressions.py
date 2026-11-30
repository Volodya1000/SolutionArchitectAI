from uuid import UUID

import pytest

from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.architecture.commands import RemoveObject
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    apply_command,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture.codec import decode_model


@pytest.mark.parametrize("raw", ['{"schema_version":[]}', '{"schema_version":{}}'])
def test_container_schema_version_returns_a_version_diagnostic(raw: str) -> None:
    decoded: DecodedModel = decode_model(raw)

    assert decoded.model is None
    assert not decoded.validation.valid
    assert len(decoded.validation.issues) == 1
    assert decoded.validation.issues[0].code == "unsupported_version"
    assert decoded.validation.issues[0].field == "schema_version"


def test_removing_a_used_platform_refuses_the_command_and_names_its_component() -> None:
    platform: ArchitectureObject = ArchitectureObject(
        UUID(int=1),
        "Platform",
        ObjectKind.PLATFORM,
        Provenance("manual", "Architect"),
    )
    component: ArchitectureObject = ArchitectureObject(
        UUID(int=2),
        "Hosted component",
        ObjectKind.COMPONENT,
        Provenance("manual", "Architect"),
        platform_id=platform.id,
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(platform, component),
    )
    assert validate_model(model).valid

    with pytest.raises(ArchitectureCommandError, match=str(component.id)):
        apply_command(model, RemoveObject(platform.id))

    assert model.objects == (platform, component)
    assert validate_model(model).valid
