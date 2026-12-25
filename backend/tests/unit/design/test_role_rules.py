from dataclasses import replace

import pytest

from backend.test_helpers.design_catalogue import (
    context_fixture,
    identifier,
    model_fixture,
    response_fixture,
)
from solution_architect_ai.application.internal.architecture.applicability.roles import (
    preflight_question,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignNeedsInput,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Attribute,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    RuleFormalization,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def test_bound_role_rule_rejects_renamed_query_component_and_preserves_rule_revision() -> None:
    base: ArchitectureModel = model_fixture()
    assert base.scope is not None
    rule: ArchitectureRule = ArchitectureRule(
        identifier("separation-rule"),
        4,
        "ANY-CODE",
        "Separate ingestion from serving user queries.",
        "Separate the two responsibilities.",
        True,
        evidence=base.requirements[0].evidence,
        formalization=RuleFormalization(
            status="confirmed",
            expression="sales_ingestion|user_query_serving",
            validator_id="component-responsibility-separation/v1",
        ),
    )
    base = replace(
        base,
        rules=(rule,),
        scope=replace(
            base.scope,
            context=(Attribute(f"responsibility_role:{identifier('req')}", "sales_ingestion"),),
        ),
        objects=tuple(
            replace(
                item,
                name="Completely renamed",
                attributes=(*item.attributes, Attribute("role", "user_query_serving")),
            )
            if item.id == identifier("component")
            else item
            for item in base.objects
        ),
    )
    context: DesignContext = context_fixture(base)
    result: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "invalid"
    assert any(
        item.code == "mandatory_role_conflict"
        and item.entity_id == rule.id
        and item.field == "choice.existing_ref"
        for item in result.diagnostics
    )


def test_unknown_role_under_bound_rule_requires_input_before_generation() -> None:
    base: ArchitectureModel = model_fixture()
    rule: ArchitectureRule = ArchitectureRule(
        identifier("rule"),
        1,
        None,
        "Separate roles.",
        "Separate roles.",
        True,
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    context: DesignContext = context_fixture(replace(base, rules=(rule,)))
    result: DesignResponse | None = preflight_question(context)
    assert result is not None
    assert isinstance(result.result, DesignNeedsInput)
    assert "роль" in result.result.question


@pytest.mark.parametrize("prefix", ["", " \n\t" * 1000])
def test_long_rule_preflight_cites_bounded_exact_nonblank_text(prefix: str) -> None:
    base: ArchitectureModel = model_fixture()
    text: str = prefix + "Separate responsibility roles. " * 150
    rule: ArchitectureRule = ArchitectureRule(
        identifier("long-rule"),
        1,
        None,
        text,
        "Separate roles.",
        True,
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    context: DesignContext = context_fixture(replace(base, rules=(rule,)))
    assert validate_model(context.model).valid
    response: DesignResponse | None = preflight_question(context)
    assert response is not None
    assert isinstance(response.result, DesignNeedsInput)
    citation: DesignCitation = response.result.available_evidence[0]
    assert citation.quote == text.lstrip()[:2000]
    assert len(citation.quote) == 2000
    assert citation.quote.strip()
    validate_design(response, context)


def test_whitespace_only_rule_preflight_has_no_fabricated_citation() -> None:
    base: ArchitectureModel = model_fixture()
    rule: ArchitectureRule = ArchitectureRule(
        identifier("blank-rule"),
        1,
        None,
        " \n\t" * 1000,
        "",
        True,
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    context: DesignContext = context_fixture(replace(base, rules=(rule,)))
    assert validate_model(context.model).valid
    response: DesignResponse | None = preflight_question(context)
    assert response is not None
    assert isinstance(response.result, DesignNeedsInput)
    assert not response.result.available_evidence
