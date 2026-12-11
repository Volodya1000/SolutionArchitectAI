"""Reproducible audit projection; this is not a persisted extraction checkpoint."""

from dataclasses import dataclass

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.context.context_models import (
    SOURCE_UNIT_POLICY_VERSION,
    ContextFragment,
    ContextPack,
    ContextPart,
    ContextPolicy,
    ContextSourceUnit,
    SourceSelection,
    SourceUnit,
)


@dataclass(frozen=True)
class SourceBinding:
    alias: str
    source: ContextFragment
    context_only: bool


@dataclass(frozen=True)
class SourceRequestManifest:
    part_id: str
    sources: tuple[SourceBinding, ...]
    units: tuple[ContextSourceUnit, ...]
    token_estimate: int


@dataclass(frozen=True)
class SourceUnitManifest:
    policy_version: str
    policy: ContextPolicy
    context_digest: str
    selection: SourceSelection
    units: tuple[SourceUnit, ...]
    requests: tuple[SourceRequestManifest, ...]


def request_manifest(part: ContextPart) -> SourceRequestManifest:
    return SourceRequestManifest(
        part.id,
        tuple(
            SourceBinding(f"f{index}", fragment, not part.owns_source(f"f{index}"))
            for index, fragment in enumerate(part.fragments)
        ),
        part.source_units,
        part.token_estimate,
    )


def source_unit_manifest(pack: ContextPack, policy: ContextPolicy) -> SourceUnitManifest:
    if (
        pack.source_selection is None
        or pack.source_unit_policy_version != SOURCE_UNIT_POLICY_VERSION
    ):
        raise Conflict("source_unit_manifest_changed")
    return SourceUnitManifest(
        pack.source_unit_policy_version,
        policy,
        pack.digest,
        pack.source_selection,
        pack.source_units,
        tuple(request_manifest(part) for part in pack.parts),
    )


def validate_source_unit_manifest(
    recorded: SourceUnitManifest, reconstructed: SourceUnitManifest
) -> None:
    # Callers reconstruct from immutable parsed documents using the exact current
    # policy/profile. A new policy cannot claim to replay the previous derivation.
    if recorded.policy_version != SOURCE_UNIT_POLICY_VERSION or recorded != reconstructed:
        raise Conflict("source_unit_manifest_changed")
