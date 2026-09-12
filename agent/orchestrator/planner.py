"""Structured task planning, finite-domain routing, and graceful degradation."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from agent.agent_protocol import AgentTask, EvidenceRef
from tools.corpus_registry import CorpusRegistry


class ResearchDomain(StrEnum):
    """Closed research-domain vocabulary; never free-form model output."""

    FINANCIALS = "财务分析"
    VALUATION = "估值建模"
    OWNERSHIP = "股东分析"
    INDUSTRY_CHAIN = "产业链分析"
    SUBSIDIARIES = "子公司分析"
    NEWS = "新闻分析"
    RISK = "风险分析"
    RATING_CREDIBILITY = "机构评级核验"
    UNSUPPORTED = "无法判定"


class ParsedQuestion(BaseModel):
    """Strict model output used only to enrich a harness-owned task."""

    objective: str = Field(min_length=4)
    issuer: str | None = None
    ticker: str | None = None
    constraints: list[str] = Field(default_factory=list)


class PlannedResearchTask(BaseModel):
    """AgentTask plus the route and evidence contract selected by the harness."""

    task: AgentTask
    domain: ResearchDomain
    expected_tools: list[str]
    required_evidence: list[str]


class NextAction(BaseModel):
    """One bounded action selected from the current evidence gap."""

    kind: Literal["tool", "complete", "partial"]
    tool: str | None = None
    arguments: dict = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    message: str


class ToolAttempt(BaseModel):
    """Normalized result from an allowlisted tool boundary."""

    tool: str
    arguments: dict = Field(default_factory=dict)
    status: Literal["success", "failed", "rejected"]
    evidence: list[EvidenceRef] = Field(default_factory=list)
    error: str | None = None


class DegradedExecution(BaseModel):
    """Outcome that preserves attempts and explains any remaining gap."""

    status: Literal["completed", "partial"]
    attempts: list[ToolAttempt]
    evidence_used: list[EvidenceRef]
    missing_evidence: list[str]
    message: str


class RoutingMetrics(BaseModel):
    """Separate format and semantic routing metrics."""

    total_questions: int
    format_successes: int
    correct_routes: int
    consistent_intents: int
    total_intents: int
    format_success_rate: float
    route_accuracy: float
    paraphrase_consistency: float


StrictQuestionParser = Callable[[str], ParsedQuestion]
ToolExecutor = Callable[[str, dict], ToolAttempt]


_DOMAIN_RULES: tuple[tuple[ResearchDomain, tuple[str, ...]], ...] = (
    (
        ResearchDomain.RATING_CREDIBILITY,
        (
            "评级可不可信",
            "评级是否可信",
            "评级可信吗",
            "评级可靠吗",
            "评级是否可靠",
            "能不能相信",
            "是否值得相信",
        ),
    ),
    (
        ResearchDomain.RISK,
        (
            "风险识别",
            "风险预测",
            "风险因素",
            "风险登记",
            "盈利质量",
            "估值风险",
            "券商利益",
            "利益相关",
            "评级偏差",
            "来源风险",
            "风险提示",
            "券商预测",
            "风险",
        ),
    ),
    (
        ResearchDomain.VALUATION,
        ("DCF", "FCFF", "WACC", "估值", "折现", "永续增长", "敏感性", "市盈率", "PE", "PB"),
    ),
    (
        ResearchDomain.OWNERSHIP,
        ("股东", "持股", "质押", "北向", "控制人", "国有", "股权"),
    ),
    (
        ResearchDomain.SUBSIDIARIES,
        ("子公司", "利润来源", "业务结构", "政府补助", "补贴"),
    ),
    (
        ResearchDomain.INDUSTRY_CHAIN,
        (
            "产业链",
            "上游",
            "下游",
            "原材料",
            "供需",
            "锗价",
            "传导",
            "出口管制",
            "出口许可",
        ),
    ),
    (ResearchDomain.NEWS, ("新闻", "媒体", "报道", "舆情", "记者")),
    (
        ResearchDomain.FINANCIALS,
        ("财报", "营收", "收入", "归母", "扣非", "利润", "现金流", "毛利率", "同比", "环比"),
    ),
)

_DOMAIN_CONFIG = {
    ResearchDomain.FINANCIALS: {
        "agent": "financial_analysis_agent",
        "tools": ["read_research_snapshot"],
        "evidence": ["2025年报主要财务数据", "2025年报利润表", "2025年报现金流量表"],
    },
    ResearchDomain.VALUATION: {
        "agent": "dcf_agent",
        "tools": ["read_research_snapshot", "read_dcf"],
        "evidence": [
            "2025年报资产负债表",
            "2025年报利润表",
            "2025年报现金流量表",
            "DCF显式假设与敏感性结果",
        ],
    },
    ResearchDomain.OWNERSHIP: {
        "agent": "ownership_agent",
        "tools": ["read_research_snapshot", "read_shareholders"],
        "evidence": ["股东结构与质押披露"],
    },
    ResearchDomain.INDUSTRY_CHAIN: {
        "agent": "industry_chain_agent",
        "tools": ["read_research_snapshot", "read_relationship_network"],
        "evidence": ["公司业务结构", "证据驱动的产业与风险传导关系"],
    },
    ResearchDomain.SUBSIDIARIES: {
        "agent": "subsidiary_analysis_agent",
        "tools": ["read_research_snapshot", "read_subsidiary_profit"],
        "evidence": ["主要子公司利润与性质披露"],
    },
    ResearchDomain.NEWS: {
        "agent": "news_agent",
        "tools": ["read_research_snapshot", "read_news"],
        "evidence": ["权威媒体报道"],
    },
    ResearchDomain.RISK: {
        "agent": "risk_agent",
        "tools": [
            "read_research_snapshot",
            "read_relationship_network",
            "read_risk_register",
        ],
        "evidence": [
            "2025年报主要财务数据",
            "证据驱动的产业与风险传导关系",
            "风险登记表与因素关联",
        ],
    },
    ResearchDomain.RATING_CREDIBILITY: {
        "agent": "rating_credibility_agent",
        "tools": ["assess_rating_credibility"],
        "evidence": ["机构评级可信度固定核验链"],
    },
    ResearchDomain.UNSUPPORTED: {
        "agent": "orchestrator",
        "tools": ["search_corpus"],
        "evidence": ["可识别的研究目标与受控数据来源"],
    },
}

_TOOL_PROVIDES = {
    "read_research_snapshot": {
        "2025年报主要财务数据",
        "2025年报资产负债表",
        "2025年报利润表",
        "2025年报现金流量表",
        "公司业务结构",
    },
    "read_dcf": {"DCF显式假设与敏感性结果"},
    "read_shareholders": {"股东结构与质押披露"},
    "read_subsidiary_profit": {"主要子公司利润与性质披露"},
    "read_news": {"权威媒体报道", "产业价格、供需或政策证据"},
    "read_risk_register": {"风险登记表与因素关联"},
    "read_relationship_network": {"证据驱动的产业与风险传导关系"},
    "assess_rating_credibility": {"机构评级可信度固定核验链"},
    "search_corpus": {"可识别的研究目标与受控数据来源"},
}


class DeepSeekQuestionParser:
    """Production parser using a strict function schema; routing stays harness-owned."""

    def __call__(self, question: str) -> ParsedQuestion:
        from tools.llm_client import chat_structured

        raw = chat_structured(
            system=(
                "提取金融研究问题的目标、公司、代码和显式约束。"
                "不得补充问题中不存在的事实，只调用给定严格函数。"
            ),
            user=question,
            name="parse_research_question",
            schema=ParsedQuestion.model_json_schema(),
        )
        return ParsedQuestion.model_validate(raw)


class OrchestratorPlanner:
    """Turn questions into bounded tasks and select tools from evidence gaps."""

    def __init__(
        self,
        available_tools: list[str],
        structured_parser: StrictQuestionParser | None = None,
        issuer_registry: CorpusRegistry | None = None,
    ) -> None:
        self.available_tools = list(dict.fromkeys(available_tools))
        self.structured_parser = structured_parser
        self.issuer_registry = issuer_registry or CorpusRegistry()

    @classmethod
    def with_deepseek(
        cls,
        available_tools: list[str],
        issuer_registry: CorpusRegistry | None = None,
    ) -> OrchestratorPlanner:
        """Build the production strict-structured DeepSeek adapter."""
        return cls(
            available_tools,
            structured_parser=DeepSeekQuestionParser(),
            issuer_registry=issuer_registry,
        )

    def plan_question(self, question: str) -> PlannedResearchTask:
        """Create a valid AgentTask and a finite route from one natural-language question."""
        question = question.strip()
        if len(question) < 4:
            question = f"研究问题：{question or '未提供'}"
        parsed = (
            self.structured_parser(question)
            if self.structured_parser is not None
            else self._deterministic_parse(question)
        )
        domain = self._route(question)
        config = _DOMAIN_CONFIG[domain]
        tools = [item for item in config["tools"] if item in self.available_tools]
        required = list(config["evidence"])
        task_id = "research-" + hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]
        question_issuers = self.issuer_registry.match_all(question)
        issuer_profile = None
        if len(question_issuers) <= 1:
            issuer_profile = (
                self.issuer_registry.resolve(parsed.issuer)
                or self.issuer_registry.resolve(parsed.ticker)
                or (question_issuers[0] if question_issuers else None)
            )
        all_issuers = question_issuers or ((issuer_profile,) if issuer_profile else ())
        multiple_issuers = len(all_issuers) > 1
        constraints = {
            "issuer": (
                None
                if multiple_issuers
                else issuer_profile.name
                if issuer_profile
                else parsed.issuer
            ),
            "ticker": (
                None
                if multiple_issuers
                else (
                    issuer_profile.ticker
                    if issuer_profile
                    else parsed.ticker or self._ticker(question)
                )
            ),
            "issuers": [
                {
                    "entity_id": issuer.entity_id,
                    "name": issuer.name,
                    "ticker": issuer.ticker,
                }
                for issuer in all_issuers
            ],
            "research_domain": domain.value,
            "required_evidence": required,
            "explicit_constraints": parsed.constraints,
        }
        return PlannedResearchTask(
            task=AgentTask(
                task_id=task_id,
                target_agent=config["agent"],
                objective=parsed.objective,
                constraints=constraints,
            ),
            domain=domain,
            expected_tools=tools,
            required_evidence=required,
        )

    def next_action(
        self,
        planned: PlannedResearchTask,
        evidence_used: list[EvidenceRef],
    ) -> NextAction:
        """Select the next tool from required evidence minus actual evidence."""
        collected = {item.location for item in evidence_used}
        missing = [
            item
            for item in planned.required_evidence
            if not any(location.startswith(item) for location in collected)
        ]
        if not missing:
            return NextAction(kind="complete", message="目标证据已全部收集。")
        for tool in planned.expected_tools:
            if _TOOL_PROVIDES.get(tool, set()).intersection(missing):
                if tool == "read_research_snapshot":
                    arguments = {"year": 2025}
                elif tool == "read_relationship_network":
                    arguments = {"question": planned.task.objective}
                elif tool == "search_corpus":
                    arguments = {"query": planned.task.objective}
                elif tool == "assess_rating_credibility":
                    arguments = {"question": planned.task.objective}
                else:
                    arguments = {}
                return NextAction(
                    kind="tool",
                    tool=tool,
                    arguments=arguments,
                    missing_evidence=missing,
                    message=f"调用 {tool} 补齐证据差集。",
                )
        return NextAction(
            kind="partial",
            missing_evidence=missing,
            message=f"缺少{'、'.join(missing)}数据，无法完成该步骤。",
        )

    def execute_with_degradation(
        self,
        planned: PlannedResearchTask,
        action: NextAction,
        execute: ToolExecutor,
    ) -> DegradedExecution:
        """Retry adjusted arguments once, then try one evidence fallback."""
        if action.kind != "tool" or action.tool is None:
            return DegradedExecution(
                status="completed" if action.kind == "complete" else "partial",
                attempts=[],
                evidence_used=[],
                missing_evidence=action.missing_evidence,
                message=action.message,
            )
        attempts = [execute(action.tool, dict(action.arguments))]
        if attempts[-1].status != "success":
            retry_arguments = self._adjust_arguments(action.arguments)
            attempts.append(execute(action.tool, retry_arguments))
        if attempts[-1].status != "success":
            fallback = self._fallback_tool(action.tool, planned.expected_tools)
            if fallback is not None:
                attempts.append(execute(fallback, {}))
        evidence = [item for attempt in attempts for item in attempt.evidence]
        if attempts[-1].status == "success":
            remaining = self.next_action(planned, evidence).missing_evidence
            return DegradedExecution(
                status="completed" if not remaining else "partial",
                attempts=attempts,
                evidence_used=evidence,
                missing_evidence=remaining,
                message="工具执行成功。" if not remaining else f"仍缺少{'、'.join(remaining)}。",
            )
        return DegradedExecution(
            status="partial",
            attempts=attempts,
            evidence_used=evidence,
            missing_evidence=action.missing_evidence,
            message=f"缺少{'、'.join(action.missing_evidence)}数据，无法完成该步骤。",
        )

    def bind_tool_evidence(
        self,
        planned: PlannedResearchTask,
        tool: str,
        source_refs: list[EvidenceRef],
    ) -> list[EvidenceRef]:
        """Bind concrete tool citations to the evidence capabilities they satisfy."""
        if not source_refs:
            return []
        capabilities = [
            item for item in planned.required_evidence if item in _TOOL_PROVIDES.get(tool, set())
        ]
        return [
            source_refs[index % len(source_refs)].model_copy(
                update={
                    "location": (f"{capability} · {source_refs[index % len(source_refs)].location}")
                }
            )
            for index, capability in enumerate(capabilities)
        ]

    @staticmethod
    def _route(question: str) -> ResearchDomain:
        upper = question.upper()
        scores = {
            domain: sum(keyword.upper() in upper for keyword in keywords)
            for domain, keywords in _DOMAIN_RULES
        }
        best = max(scores, key=scores.get)
        return best if scores[best] else ResearchDomain.UNSUPPORTED

    def _deterministic_parse(self, question: str) -> ParsedQuestion:
        issuer = self.issuer_registry.match_text(question)
        return ParsedQuestion(
            objective=question,
            issuer=issuer.name if issuer else None,
            ticker=issuer.ticker if issuer else self._ticker(question),
        )

    @staticmethod
    def _ticker(question: str) -> str | None:
        match = re.search(r"(?<!\d)(\d{6})(?:\.(SZ|SH|BJ))?(?!\d)", question, re.I)
        if not match:
            return None
        suffix = match.group(2)
        return f"{match.group(1)}.{suffix.upper()}" if suffix else match.group(1)

    @staticmethod
    def _adjust_arguments(arguments: dict) -> dict:
        adjusted = dict(arguments)
        adjusted.pop("year", None)
        adjusted.pop("period", None)
        return adjusted

    @staticmethod
    def _fallback_tool(tool: str, expected_tools: list[str]) -> str | None:
        candidates = {
            "read_dcf": "read_research_snapshot",
            "read_news": "read_research_snapshot",
        }
        fallback = candidates.get(tool)
        return fallback if fallback in expected_tools and fallback != tool else None


def evaluate_routing(planner: OrchestratorPlanner, golden_set) -> RoutingMetrics:
    """Evaluate format success separately from domain/tool-chain correctness."""
    total = 0
    format_successes = 0
    correct_routes = 0
    consistent_intents = 0
    for case in golden_set.cases:
        routes = []
        for question in case.question_variants:
            total += 1
            try:
                planned = planner.plan_question(question)
                AgentTask.model_validate(planned.task)
                format_successes += 1
            except ValidationError:
                continue
            route_key = (planned.domain.value, tuple(planned.expected_tools))
            routes.append(route_key)
            if (
                planned.domain.value == case.expected_domain
                and planned.expected_tools == case.expected_tools
            ):
                correct_routes += 1
        if len(routes) == len(case.question_variants) and len(set(routes)) == 1:
            consistent_intents += 1
    intents = len(golden_set.cases)
    return RoutingMetrics(
        total_questions=total,
        format_successes=format_successes,
        correct_routes=correct_routes,
        consistent_intents=consistent_intents,
        total_intents=intents,
        format_success_rate=format_successes / total if total else 0.0,
        route_accuracy=correct_routes / total if total else 0.0,
        paraphrase_consistency=consistent_intents / intents if intents else 0.0,
    )
