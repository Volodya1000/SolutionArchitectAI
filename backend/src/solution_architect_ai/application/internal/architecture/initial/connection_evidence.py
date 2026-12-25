"""Attach explicit transport facts only to the directed calls their sources describe."""

import re
from collections.abc import Iterator
from typing import Final, NamedTuple

from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
)
from solution_architect_ai.application.models.inbound.first_design import (
    ConnectionDetails,
    DesignCall,
    FirstDesign,
    ProvenConnection,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalEvidence

# Do not derive authentication, transport security or default ports from a protocol.
_PROTOCOL: Final[re.Pattern[str]] = re.compile(
    r"\b(?:https?|grpcs?|amqps?|wss?|tcp|udp|mqtt|sftp)\b", re.I
)
_METHOD: Final[re.Pattern[str]] = re.compile(
    r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+"
    r"(?:(?P<scheme>https?)://[\w.-]+(?P<port>:\d+)?)?"
    r"(?P<path>/[a-z0-9_./{}%~-]*)(?![\w/?#])",
    re.I,
)
_PORT: Final[re.Pattern[str]] = re.compile(
    r"(?:\b(?:порт|порту|порта|порте|port)\b\s*[:=№]?\s*|\bhttps?://[\w.-]+:"
    r"|\bhttps?:\s*|\bhttps[/ ](?=\d\d))"
    r"([0-9]{1,5})(?![\w.-]*\d)\b",
    re.I,
)
_TABLE_PORT: Final[re.Pattern[str]] = re.compile(
    r"\b(?:https?|grpcs?|amqps?|wss?|tcp|udp|mqtt|sftp)\s*\|\s*([0-9]{1,5})\s*\|", re.I
)
_SECURITY: Final[re.Pattern[str]] = re.compile(
    r"\b(?:m?TLS(?:\s*1\.[0-3])?|OAuth\s*2(?:\.0)?|JWT|без\s+(?:параметров\s+и\s+)?"
    r"(?:авторизации|аутентификации)|no authentication)\b",
    re.I,
)
_MODE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:асинхронн\w*|синхронн\w*|a?sync(?:hronous(?:ly)?)?)\b", re.I
)
_SHARED: Final[re.Pattern[str]] = re.compile(
    r"\b(?:(?P<pair>ОБА|для обеих|для обоих|both)|все|для всех|all)\s+"
    r"(?:(?:асинхронн\w*|синхронн\w*|a?sync(?:hronous)?)\s+)?(?:вызов\w*|запрос\w*|calls|requests)\b",
    re.I,
)
_UNCERTAIN: Final[re.Pattern[str]] = re.compile(
    r"\?|\b(?:не|кроме|или|либо|возможно|например|планируется|вместо|запрещ\w*|нельзя|"
    r"or|except|not|for example|forbidden|prohibited)\b",
    re.I,
)
_DIRECTED: Final[re.Pattern[str]] = re.compile(
    r"(?:[-+*•]\s+)?(?P<caller>[^→:!?\n]{1,95}?)\s*(?:→|->|⇒)\s*"
    r"(?P<receiver>[^→:!?\n]{1,95}?)\s*:\s*(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+\S+.*",
    re.I,
)


def _endpoint(value: str) -> str:
    name: str = value.strip()
    # A closing quote can belong to the name itself, e.g. Сервис «Часы».
    if len(name) > 2 and (name[0], name[-1]) in {("«", "»"), ("“", "”"), ('"', '"'), ("'", "'")}:
        return name[1:-1].strip()
    return name


def endpoint_identity(name: str) -> str:
    # Same equivalence as participant uniqueness. Do not infer abbreviations or old names.
    return " ".join(name.casefold().split())


def _directed(quote: str, source: str, target: str) -> bool:
    contract: re.Match[str] | None = _DIRECTED.fullmatch(quote)
    if contract:
        return endpoint_identity(_endpoint(contract["caller"])) == endpoint_identity(
            source
        ) and endpoint_identity(_endpoint(contract["receiver"])) == endpoint_identity(target)
    left: str = re.escape(source)
    right: str = re.escape(target)
    return bool(
        re.search(
            rf"(?<!\w){left}(?!\w)[»\"'”]*\s*"
            rf"(?:→|->|⇒|\||вызывает|обращается к|calls)\s*[«\"'“]*(?<!\w){right}(?!\w)",
            quote,
            re.I,
        )
    )


def _clauses(text: str) -> Iterator[str]:
    for part in re.split(r"\n|(?<=[.!?;])\s+", text):
        if part.strip() and not _UNCERTAIN.search(part):
            yield part.strip()


def _applies(quote: str, call: DesignCall, design: FirstDesign, ref: str) -> bool:
    shared: re.Match[str] | None = _SHARED.search(quote)
    if shared:
        # An unrelated operation neither invalidates nor inherits a pair contract.
        scoped: bool = shared["pair"] is None or sum(ref in c.refs for c in design.calls) == 2
        return scoped and not re.search(r"→|->|⇒|\|", quote)
    names: dict[str, str] = {p.key: p.name for p in design.participants}
    matches: list[str] = [
        c.key
        for c in design.calls
        if ref in c.refs and _directed(quote, names[c.caller], names[c.target])
    ]
    return matches == [call.key] and len(re.findall(r"→|->|⇒", quote)) <= 1


def _security(value: str) -> str:
    if value.casefold().startswith("без "):
        return "Без " + value.rsplit(maxsplit=1)[-1].casefold()
    return value


def _mode(value: str) -> str:
    return "Асинхронный" if value.casefold().startswith(("асинхрон", "async")) else "Синхронный"


def _facts(quote: str) -> ConnectionDetails | None:
    endpoints: set[str] = {
        f"{m[1].upper()} {m['path'].rstrip('.')}" for m in _METHOD.finditer(quote)
    }
    # Words such as 'sync' or 'jwt' in a hostname or route do not specify call settings.
    quote = _METHOD.sub(r"\g<scheme>\g<port>", quote)
    protocols: set[str] = {m[0].upper() for m in _PROTOCOL.finditer(quote)}
    ports: set[int] = {
        int(m[1]) for pattern in (_PORT, _TABLE_PORT) for m in pattern.finditer(quote)
    }
    security: list[str] = list(dict.fromkeys(_security(m[0]) for m in _SECURITY.finditer(quote)))
    modes: set[str] = {_mode(m[0]) for m in _MODE.finditer(quote)}
    if not any((endpoints, protocols, ports, security, modes)):
        return None
    if any(len(values) > 1 for values in (endpoints, protocols, ports, modes)):
        return None
    access: str = ", ".join(security)
    if any(p < 1 or p > 65535 for p in ports) or len(access) > 160:
        return None
    endpoint: str | None = next(iter(endpoints), None)
    if endpoint and len(endpoint) > 160:
        return None
    return ConnectionDetails(
        endpoint=endpoint,
        protocol=next(iter(protocols), None),
        port=next(iter(ports), None),
        security=access or None,
        mode=next(iter(modes), None),
    )


def _quotes(evidence: ProposalEvidence) -> Iterator[str]:
    if evidence.kind == "answer":
        if evidence.analysis_ref and not evidence.analysis_ref.unverified_assumption:
            yield evidence.quote
        return
    for pin in evidence.sources:
        yield pin.quote


def _paired_contract(clause: str) -> bool:
    scope: re.Match[str] | None = _SHARED.match(clause)
    return (
        scope is not None
        and scope["pair"] is not None
        and not re.search(r"→|->|⇒|\|", clause)
        and _facts(clause) is not None
    )


def paired_call_refs(context: FirstDesignContext) -> tuple[str, ...]:
    """Use only live, affirmative transport clauses scoped explicitly to two calls."""
    return tuple(
        alias
        for alias, ground in context.grounds.items()
        if any(
            _paired_contract(clause)
            for quote in _quotes(ground.evidence)
            for clause in _clauses(quote)
        )
    )


class DirectedCall(NamedTuple):
    ref: str
    caller: str
    receiver: str


def _explicit_routes(ref: str, text: str) -> Iterator[DirectedCall]:
    # Only a standalone directed API contract is binding. A mention of a port in
    # a narrative, alternative, negative example or unrelated URL is not a call.
    for candidate in _clauses(text):
        if not _METHOD.search(candidate) or not _PORT.search(candidate):
            continue
        contract: re.Match[str] | None = _DIRECTED.fullmatch(candidate)
        if contract and len(re.findall(r"→|->|⇒", candidate)) == 1:
            yield DirectedCall(ref, _endpoint(contract["caller"]), _endpoint(contract["receiver"]))


def directed_calls(context: FirstDesignContext) -> tuple[DirectedCall, ...]:
    return tuple(
        dict.fromkeys(
            route
            for alias, ground in context.grounds.items()
            for quote in _quotes(ground.evidence)
            for route in _explicit_routes(alias, quote)
        )
    )


def directed_bindings(
    context: FirstDesignContext, design: FirstDesign
) -> dict[DirectedCall, tuple[str, ...]]:
    """Match the same aliases and ordered endpoints supplied as structured evidence."""
    names: dict[str, str] = {p.key: endpoint_identity(p.name) for p in design.participants}
    return {
        route: tuple(
            call.key
            for call in design.calls
            if route.ref in call.refs
            and names[call.caller] == endpoint_identity(route.caller)
            and names[call.target] == endpoint_identity(route.receiver)
        )
        for route in directed_calls(context)
    }


def missing_binding_field(route: DirectedCall, design: FirstDesign) -> str:
    keys: dict[str, str] = {endpoint_identity(p.name): p.key for p in design.participants}
    caller: str | None = keys.get(endpoint_identity(route.caller))
    receiver: str | None = keys.get(endpoint_identity(route.receiver))
    if caller is None:
        return "caller"
    if receiver is None:
        return "receiver"
    if any(call.caller == caller and call.target == receiver for call in design.calls):
        return "invocation.refs"
    return "call_path"


def _from_pin(
    text: str, design: FirstDesign, call: DesignCall, ref: str
) -> ProvenConnection | None:
    # A document may state the common mode once and list each endpoint
    # separately. Keep only clauses scoped to this call, from the same pin.
    clauses: list[str] = [part for part in _clauses(text) if _applies(part, call, design, ref)]
    facts: ConnectionDetails | None = _facts("\n".join(clauses))
    if facts is None:
        return None
    return ProvenConnection(
        call_key=call.key,
        ref=ref,
        quote=clauses[0] if len(clauses) == 1 else text,
        endpoint=facts.endpoint,
        protocol=facts.protocol,
        port=facts.port,
        security=facts.security,
        mode=facts.mode,
    )


def _matches(
    context: FirstDesignContext, design: FirstDesign, call: DesignCall
) -> Iterator[ProvenConnection]:
    for ref in call.refs:
        evidence: ProposalEvidence = context.grounds[ref].evidence
        for text in _quotes(evidence):
            fact: ProvenConnection | None = _from_pin(text, design, call, ref)
            if fact is not None:
                yield fact


def proven_connections(
    context: FirstDesignContext, design: FirstDesign
) -> tuple[ProvenConnection, ...]:
    rows: list[ProvenConnection] = []
    for call in design.calls:
        matches: tuple[ProvenConnection, ...] = tuple(_matches(context, design, call))
        # Never combine conflicting pins or borrow missing fields from another source.
        if matches and all(
            candidate.model_dump(exclude={"ref", "quote"})
            == matches[0].model_dump(exclude={"ref", "quote"})
            for candidate in matches[1:]
        ):
            rows.append(matches[0])
    return tuple(rows)
