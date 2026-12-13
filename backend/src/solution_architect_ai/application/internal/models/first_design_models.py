from typing import Literal

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignRecord,
    DesignText,
)
from solution_architect_ai.application.models.inbound.first_design import FirstDesign


class FirstDesignQuestion(DesignRecord):
    tag: Literal["needs_input"]
    question: DesignText
    gap: DesignText
    dependent_decision: DesignText


class FirstDesignResponse(DesignRecord):
    result: FirstDesign | FirstDesignQuestion
