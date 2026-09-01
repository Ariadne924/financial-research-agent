"""Deterministic task routing for focused tool visibility and complexity."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from agent.schemas import ResearchTask


class TaskRoute(BaseModel):
    """Harness-owned route selected before model-directed execution."""

    domain: Literal[
        "financials",
        "valuation",
        "ownership",
        "subsidiaries",
        "news",
        "mixed",
        "general",
    ]
    reasoning_scenario: Literal["A", "B", "C", "D"]
    visible_tools: list[str]


def route_research_task(
    task: ResearchTask,
    available_tools: list[str],
) -> TaskRoute:
    """Route a research question without granting additional authority."""
    question = task.question.upper()
    matches: list[tuple[str, set[str]]] = []
    rules = [
        (
            "valuation",
            {"估值", "PE", "PB", "DCF", "FCFF", "WACC", "折现"},
        ),
        (
            "ownership",
            {"股东", "持股", "质押", "北向", "控制人", "国有"},
        ),
        (
            "subsidiaries",
            {"子公司", "利润来源", "业务结构", "补贴"},
        ),
        ("news", {"新闻", "媒体", "舆情", "报道"}),
        (
            "financials",
            {"财报", "收入", "利润", "现金流", "毛利率", "盈利质量"},
        ),
    ]
    for domain, keywords in rules:
        if any(keyword.upper() in question for keyword in keywords):
            matches.append((domain, keywords))

    tool_map = {
        "financials": {"read_research_snapshot"},
        "valuation": {
            "read_research_snapshot",
            "read_valuation",
            "read_dcf",
        },
        "ownership": {"read_research_snapshot", "read_shareholders"},
        "subsidiaries": {
            "read_research_snapshot",
            "read_subsidiary_profit",
        },
        "news": {"read_research_snapshot", "read_news"},
    }
    available = set(available_tools)
    if task.output_kind == "investment_memo" or len(matches) > 1:
        return TaskRoute(
            domain="mixed",
            reasoning_scenario="D",
            visible_tools=sorted(available),
        )
    if not matches:
        return TaskRoute(
            domain="general",
            reasoning_scenario="D",
            visible_tools=sorted(available),
        )
    domain = matches[0][0]
    scenario = "C" if domain in {"valuation", "ownership"} else "B"
    return TaskRoute(
        domain=domain,
        reasoning_scenario=scenario,
        visible_tools=sorted(tool_map[domain] & available),
    )
