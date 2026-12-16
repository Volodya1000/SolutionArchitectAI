import json
from dataclasses import asdict, dataclass
from hashlib import sha256

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
    ContextPolicy,
)
from solution_architect_ai.application.internal.prompts.correction import (
    CORRECTION_HASH,
    LEGACY_CORRECTION,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    context_builder_version,
)
from solution_architect_ai.application.internal.prompts.revisions import PromptRevision
from solution_architect_ai.application.models.outbound.structured_models import (
    Renderer,
    StructuredMessage,
)
from solution_architect_ai.domain.documents import ParsedDocument


@dataclass(frozen=True)
class ContextIdentity:
    prompt: str
    prompt_hash: str
    rendered_prompt_hash: str
    builder_version: str
    parsers: list[tuple[str, str]]
    structures: list[str]
    schema: str
    correction_hash: str
    scope: str
    parts: list[str]
    policy: ContextPolicy


@dataclass(frozen=True)
class ContextRendering:
    prompt: PromptRevision
    messages: tuple[StructuredMessage, ...]
    renderer: Renderer = Renderer.CURRENT


def part_digest(
    fragments: tuple[ContextFragment, ...], primary_fragment_ids: frozenset[str] | None = None
) -> str:
    identity: str = "|".join(
        f"{item.version_id}:{item.sha256}:{item.fragment_id}:{item.offset}:"
        f"{item.locator}:{item.text}:{item.table_header}"
        for item in fragments
    )
    if primary_fragment_ids is not None:
        identity += "|primary:" + ",".join(sorted(primary_fragment_ids))
    return sha256(identity.encode()).hexdigest()


def context_digest(
    documents: tuple[ParsedDocument, ...],
    parts: tuple[ContextPart, ...],
    scope: str,
    schema: str,
    policy: ContextPolicy,
    rendered: ContextRendering,
) -> str:
    builder: str = context_builder_version(rendered.prompt.version, rendered.renderer)
    identity: ContextIdentity = ContextIdentity(
        rendered.prompt.version,
        rendered.prompt.text_hash,
        sha256(
            json.dumps(
                [(item.role.value, item.content) for item in rendered.messages], ensure_ascii=False
            ).encode()
        ).hexdigest(),
        "context-11" if builder == "adaptive-context-1" else builder,
        [(str(doc.version_id), doc.parser_version) for doc in documents],
        [
            sha256(
                json.dumps(asdict(doc.structure), default=str, sort_keys=True).encode()
            ).hexdigest()
            if doc.structure
            else ""
            for doc in documents
        ],
        schema,
        sha256(LEGACY_CORRECTION.encode()).hexdigest()
        if rendered.renderer == Renderer.LEGACY
        else CORRECTION_HASH,
        scope,
        [part.id for part in parts],
        policy,
    )
    payload: dict[str, object] = asdict(identity)
    if rendered.renderer != Renderer.LEGACY:
        payload["renderer"] = rendered.renderer
        payload["requests"] = [
            sha256(
                json.dumps(
                    [
                        part.extraction_contract_version,
                        [(m.role, m.content) for m in part.messages],
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            for part in parts
        ]
    return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
