"""Attach explicit transport facts only to the directed calls their sources describe."""

import re
from collections.abc import Iterator
from typing import Final, NamedTuple

from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
)
from solution_architect_ai.application.models.inbound.first_design import (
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
_BOTH: Final[re.Pattern[str]] = re.compile(
    r"\b(?:ОБА|все|для обеих|для обоих|для всех|all|both)\s+"
    r"(?:(?:асинхронн\w*|синхронн\w*|a?sync(?:hronous)?)\s+)?(?:вызов\w*|запрос\w*|calls|requests)\b",
    re.I,
)
_UNCERTAIN: Final[re.Pattern[str]] = re.compile(
    r"\?|\b(?:не|кроме|или|либо|возможно|например|планируется|вместо|or|except|not|for example)\b",
    re.I,
)


def _directed(quote: str, source: str, target: str) -> bool:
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


def _applies(quote: str, call: DesignCall, design: FirstDesign) -> bool:
    if _UNCERTAIN.search(quote):
        return False
    shared: re.Match[str] | None = _BOTH.search(quote)
    if shared:
        all_calls: bool = shared[0].casefold().startswith(("все", "для всех", "all"))
        return (all_calls or len(design.calls) == 2) and not re.search(r"→|->|⇒|\|", quote)
    names: dict[str, str] = {p.key: p.name for p in design.participants}
    matches: list[str] = [
        c.key for c in design.calls if _directed(quote, names[c.caller], names[c.target])
    ]
    return matches == [call.key] and len(re.findall(r"→|->|⇒", quote)) <= 1


def _security(value: str) -> str:
    if value.casefold().startswith("без "):
        return "Без " + value.split()[-1].casefold()
    return value


def _mode(value: str) -> str:
    return "Асинхронный" if value.casefold().startswith(("асинхрон", "async")) else "Синхронный"


def _facts(call: DesignCall, ref: str, quote: str, *, source: str) -> ProvenConnection | None:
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
    return ProvenConnection(
        call_key=call.key,
        ref=ref,
        quote=source,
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


class DirectedCall(NamedTuple):
    ref: str
    caller: str
    receiver: str


_DIRECTED: Final[re.Pattern[str]] = re.compile(
    r"(?P<caller>[^→:!?\n]{1,95}?)\s*(?:→|->|⇒)\s*(?P<receiver>[^→:!?\n]{1,95}?)\s*:\s*"
    r"(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+\S+.*",
    re.I,
)


def _explicit_routes(ref: str, text: str) -> Iterator[DirectedCall]:
    # Only a standalone directed API contract is binding. A mention of a port in
    # a narrative, alternative, negative example or unrelated URL is not a call.
    for clause in re.split(r"\n|(?<=[.!?;])\s+", text):
        candidate: str = clause.strip()
        if (
            _UNCERTAIN.search(candidate)
            or not _METHOD.search(candidate)
            or not _PORT.search(candidate)
        ):
            continue
        contract: re.Match[str] | None = _DIRECTED.fullmatch(candidate)
        if contract and len(re.findall(r"→|->|⇒", candidate)) == 1:
            yield DirectedCall(
                ref, contract["caller"].strip(" «»“”\"'"), contract["receiver"].strip(" «»“”\"'")
            )


def directed_calls(context: FirstDesignContext) -> tuple[DirectedCall, ...]:
    return tuple(
        dict.fromkeys(
            route
            for alias, ground in context.grounds.items()
            for quote in _quotes(ground.evidence)
            for route in _explicit_routes(alias, quote)
        )
    )


def covers_directed_apis(context: FirstDesignContext, design: FirstDesign) -> bool:
    """Check the same nominal endpoints that were supplied as structured evidence."""
    names: dict[str, str] = {p.key: p.name.casefold() for p in design.participants}
    supplied: set[DirectedCall] = {
        DirectedCall(ref, names[call.caller], names[call.target])
        for call in design.calls
        for ref in call.refs
    }
    return all(
        DirectedCall(route.ref, route.caller.casefold(), route.receiver.casefold()) in supplied
        for route in directed_calls(context)
    )


def _from_pin(
    text: str, design: FirstDesign, call: DesignCall, ref: str
) -> ProvenConnection | None:
    # A document may state the common mode once and list each endpoint
    # separately. Keep only clauses scoped to this call, from the same pin.
    clauses: list[str] = [
        part.strip()
        for part in re.split(r"\n|(?<=[.!?;])\s+", text)
        if part.strip() and _applies(part, call, design)
    ]
    if not clauses:
        return None
    return _facts(call, ref, "\n".join(clauses), source=clauses[0] if len(clauses) == 1 else text)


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
