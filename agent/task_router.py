"""Compatibility route view backed by the evidence-gap orchestrator."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from agent.agent_protocol import AgentTask
from agent.orchestrator.planner import (
    OrchestratorPlanner,
    PlannedResearchTask,
    ResearchDomain,
)
from agent.schemas import ResearchTask


class TaskRoute(BaseModel):
    """Harness-owned route selected before model-directed execution."""

    domain: Literal[
        "financials",
        "valuation",
        "ownership",
        "subsidiaries",
        "industry_chain",
        "news",
        "risk",
        "rating_credibility",
        "mixed",
        "general",
    ]
    reasoning_scenario: Literal["A", "B", "C", "D"]
    visible_tools: list[str]
    agent_task: AgentTask | None = None


_COMPATIBILITY_DOMAIN = {
    ResearchDomain.FINANCIALS: "financials",
    ResearchDomain.VALUATION: "valuation",
    ResearchDomain.OWNERSHIP: "ownership",
    ResearchDomain.SUBSIDIARIES: "subsidiaries",
    ResearchDomain.INDUSTRY_CHAIN: "industry_chain",
    ResearchDomain.NEWS: "news",
    ResearchDomain.RISK: "risk",
    ResearchDomain.RATING_CREDIBILITY: "rating_credibility",
    ResearchDomain.UNSUPPORTED: "general",
}


def route_research_task(
    task: ResearchTask,
    available_tools: list[str],
    planned_task: PlannedResearchTask | None = None,
) -> TaskRoute:
    """Expose the structured route through the legacy ResearchAgent seam."""
    planned = planned_task or OrchestratorPlanner(available_tools).plan_question(task.question)
    if task.output_kind == "investment_memo":
        return TaskRoute(
            domain="mixed",
            reasoning_scenario="D",
            visible_tools=sorted(set(available_tools)),
            agent_task=planned.task,
        )
    domain = _COMPATIBILITY_DOMAIN[planned.domain]
    scenario = (
        "D"
        if planned.domain == ResearchDomain.UNSUPPORTED
        else "C"
        if planned.domain
        in {
            ResearchDomain.VALUATION,
            ResearchDomain.OWNERSHIP,
            ResearchDomain.RISK,
            ResearchDomain.RATING_CREDIBILITY,
        }
        else "B"
    )
    visible = (
        sorted(set(available_tools))
        if planned.domain == ResearchDomain.UNSUPPORTED
        else planned.expected_tools
    )
    return TaskRoute(
        domain=domain,
        reasoning_scenario=scenario,
        visible_tools=visible,
        agent_task=planned.task,
    )
