"""Deterministic risk register from reported facts and curated factor links.

This module deliberately does not estimate probabilities.  It separates risk
signals already observable in financial statements from factor associations
that still require monitoring evidence.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["low", "medium", "high"]
RiskStatus = Literal["已观察到财务信号", "待验证语料关联", "已披露来源风险"]


class RiskItem(BaseModel):
    """One auditable risk hypothesis without an uncalibrated probability."""

    risk_id: str
    title: str
    category: Literal["financial", "valuation", "operational", "market", "policy", "source"]
    priority: RiskLevel
    impact: RiskLevel
    evidence_strength: RiskLevel
    status: RiskStatus
    fact_pattern: str
    mechanism: str
    monitoring: list[str] = Field(default_factory=list)
    trigger_condition: str
    falsifier: str
    evidence_ids: list[str] = Field(default_factory=list)
    factor_links: list[str] = Field(default_factory=list)
    methodology: str


class RiskRegister(BaseModel):
    """Versioned result consumed by tools, reports, tests, and the UI."""

    schema_version: int = 1
    company: str
    as_of: str
    summary: str
    risks: list[RiskItem]
    methodology: list[str]
    limitations: list[str]


def _metric(report: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    return report.get("headline_fields", {}).get(name, {})


def _annual_evidence_id(report: Mapping[str, Any], field: str) -> str:
    return f"annual-report-{report.get('year', 'unknown')}-{field}"


def _financial_risks(report: Mapping[str, Any]) -> list[RiskItem]:
    revenue = _metric(report, "revenue")
    profit = _metric(report, "net_profit_attr")
    deducted = _metric(report, "net_profit_deducted")
    cash_flow = _metric(report, "op_cash_flow")
    risks: list[RiskItem] = []

    if (revenue.get("yoy") or 0) > 0 and (profit.get("yoy") or 0) < 0:
        risks.append(
            RiskItem(
                risk_id="financial-revenue-profit-divergence",
                title="收入增长未转化为利润增长",
                category="financial",
                priority="high",
                impact="high",
                evidence_strength="high",
                status="已观察到财务信号",
                fact_pattern=(
                    f"营收同比 {revenue.get('yoy'):.2f}%，归母净利润同比 {profit.get('yoy'):.2f}%。"
                ),
                mechanism="收入扩张但利润下滑，说明成本、产品结构或期间费用可能吞噬增量收入。",
                monitoring=["分产品毛利率", "期间费用率", "扣非净利润"],
                trigger_condition="下一报告期收入仍增长而扣非净利润未改善。",
                falsifier="扣非净利润与经营现金流同比转正，且主要业务毛利率改善。",
                evidence_ids=[
                    _annual_evidence_id(report, "revenue"),
                    _annual_evidence_id(report, "net_profit_attr"),
                ],
                methodology="deterministic_financial_rule",
            )
        )

    if (profit.get("value") or 0) > 0 and (cash_flow.get("value") or 0) < 0:
        risks.append(
            RiskItem(
                risk_id="financial-cash-conversion",
                title="利润与经营现金流背离",
                category="financial",
                priority="high",
                impact="high",
                evidence_strength="high",
                status="已观察到财务信号",
                fact_pattern=(
                    f"归母净利润 {profit.get('value') / 1e8:.2f} 亿元，"
                    f"经营现金流 {cash_flow.get('value') / 1e8:.2f} 亿元。"
                ),
                mechanism="账面盈利尚未形成经营现金流入，可能放大营运资金与外部融资需求。",
                monitoring=["应收账款周转天数", "存货周转天数", "经营现金流"],
                trigger_condition="经营现金流连续两个报告期为负，或应收/存货继续快于收入增长。",
                falsifier="经营现金流转正并与扣非利润方向一致。",
                evidence_ids=[
                    _annual_evidence_id(report, "net_profit_attr"),
                    _annual_evidence_id(report, "op_cash_flow"),
                ],
                methodology="deterministic_financial_rule",
            )
        )

    if (profit.get("value") or 0) > 0 and (deducted.get("value") or 0) <= 0:
        risks.append(
            RiskItem(
                risk_id="financial-nonrecurring-dependence",
                title="归母盈利但扣非亏损",
                category="financial",
                priority="high",
                impact="medium",
                evidence_strength="high",
                status="已观察到财务信号",
                fact_pattern=(
                    f"归母净利润 {profit.get('value') / 1e8:.2f} 亿元，"
                    f"扣非净利润 {deducted.get('value') / 1e8:.2f} 亿元。"
                ),
                mechanism="报表盈利对非经常性损益存在依赖，持续经营盈利基础偏弱。",
                monitoring=["扣非净利润", "非经常性损益明细", "政府补助"],
                trigger_condition="下一报告期扣非净利润仍为负。",
                falsifier="扣非净利润连续转正，且与经营现金流相互印证。",
                evidence_ids=[
                    _annual_evidence_id(report, "net_profit_attr"),
                    _annual_evidence_id(report, "net_profit_deducted"),
                ],
                methodology="deterministic_financial_rule",
            )
        )
    return risks


def _valuation_risk(pe_view: Mapping[str, Any] | None) -> list[RiskItem]:
    if not pe_view:
        return []
    current = pe_view.get("current_pe_ttm")
    reference = pe_view.get("reference_pe_mean")
    percentile = pe_view.get("available_period", {}).get("percentile")
    if current is None or reference is None:
        return []
    priority: RiskLevel = "high" if (percentile or 0) >= 85 else "medium"
    return [
        RiskItem(
            risk_id="valuation-pe-compression",
            title="PE 均值回归与盈利兑现风险",
            category="valuation",
            priority=priority,
            impact="high",
            evidence_strength="medium",
            status="已观察到财务信号",
            fact_pattern=(
                f"当前 PE(TTM) {current:.2f}x，历史正值样本缩尾算术均值 "
                f"{reference:.2f}x，样本分位 {percentile if percentile is not None else '—'}%。"
            ),
            mechanism="当前估值对未来盈利兑现要求较高；若盈利不及预期，估值倍数与盈利可同时承压。",
            monitoring=["实际与一致预期差", "扣非 EPS", "PE(TTM) 历史分位"],
            trigger_condition="扣非 EPS 未按市场隐含路径改善，但 PE 仍高于历史均值。",
            falsifier="扣非 EPS 与现金流持续超预期，使 PE 在股价不下跌时自然回落。",
            evidence_ids=["market-pe-history"],
            methodology=pe_view.get("reference_pe_method", "declared_arithmetic_mean"),
        )
    ]


def _corpus_risks(graph: Mapping[str, Any]) -> list[RiskItem]:
    nodes = {item["id"]: item for item in graph.get("nodes", [])}
    reliability = {
        item["id"]: item.get("reliability", "curated") for item in graph.get("evidence", [])
    }
    risks = []
    for edge in graph.get("edges", []):
        if edge.get("direction") not in {"negative", "mixed"}:
            continue
        evidence_ids = list(edge.get("evidence_ids", []))
        strengths = {reliability.get(item, "curated") for item in evidence_ids}
        strength: RiskLevel = "high" if "primary" in strengths else "medium"
        source = nodes.get(edge.get("source"), {}).get("label", edge.get("source"))
        target = nodes.get(edge.get("target"), {}).get("label", edge.get("target"))
        risks.append(
            RiskItem(
                risk_id=f"corpus-{edge['id']}",
                title=f"{edge.get('label', source)}：{source} → {target}",
                category=(
                    "policy"
                    if nodes.get(edge.get("source"), {}).get("kind") == "policy"
                    else "market"
                    if nodes.get(edge.get("source"), {}).get("kind") == "market"
                    else "operational"
                ),
                priority="medium",
                impact="medium",
                evidence_strength=strength,
                status="待验证语料关联",
                fact_pattern="语料图谱记录了该因素与公司业务的负向或混合传导关系；未认定风险已发生。",
                mechanism=edge.get("thesis", "尚缺传导机制说明。"),
                monitoring=[
                    item.strip() for item in edge.get("monitoring", "").split("、") if item.strip()
                ],
                trigger_condition=f"监测指标连续向不利方向变化，并传导至{target}的收入、毛利率或现金流。",
                falsifier=f"监测指标未恶化，或{target}的披露数据显示传导关系未成立。",
                evidence_ids=evidence_ids,
                factor_links=[edge["id"]],
                methodology="curated_corpus_factor_link",
            )
        )
    return risks


def _source_disclosure_risks(graph: Mapping[str, Any]) -> list[RiskItem]:
    """Turn explicit broker disclaimers into review flags, never allegations."""
    referenced = {
        evidence_id
        for edge in graph.get("edges", [])
        for evidence_id in edge.get("evidence_ids", [])
    }
    risks = []
    for evidence in graph.get("evidence", []):
        if (
            evidence.get("id") not in referenced
            or evidence.get("interest_status") != "general_disclosure"
        ):
            continue
        publisher = evidence.get("publisher") or evidence.get("title") or "券商研究来源"
        disclosure = evidence.get("interest_disclosure") or (
            "来源含一般性潜在利益相关声明；不证明存在具体利益关系。"
        )
        risks.append(
            RiskItem(
                risk_id=f"source-{evidence['id']}",
                title=f"{publisher}研究来源的利益相关披露",
                category="source",
                priority="medium",
                impact="medium",
                evidence_strength="high",
                status="已披露来源风险",
                fact_pattern=disclosure,
                mechanism=(
                    "券商盈利预测、目标价和评级可能受研究假设、客户关系或业务关系影响；"
                    "因此只能作为外部交叉验证，不能替代财报事实与自主估值。"
                ),
                monitoring=["预测假设差异", "实际业绩偏差", "评级与目标价调整"],
                trigger_condition="券商预测明显偏离历史经营区间，且未充分解释关键假设。",
                falsifier="自主模型、其他独立来源与后续实际业绩持续印证该券商判断。",
                evidence_ids=[evidence["id"]],
                methodology="source_interest_disclosure_review",
            )
        )
    return risks


def build_risk_register(
    financial_report: Mapping[str, Any],
    factor_graph: Mapping[str, Any],
    pe_view: Mapping[str, Any] | None = None,
    *,
    company: str,
) -> RiskRegister:
    """Build a ranked register from financial rules and curated factor edges.

    Args:
        financial_report: One structured annual/interim report with headline fields.
        factor_graph: Curated nodes, edges, and evidence references.
        pe_view: Optional historical PE view with a declared mean method.
        company: Issuer label displayed in reports.

    Returns:
        A versioned register.  ``priority`` is a triage label, not a probability.
    """
    risks = (
        _financial_risks(financial_report)
        + _valuation_risk(pe_view)
        + _corpus_risks(factor_graph)
        + _source_disclosure_risks(factor_graph)
    )
    priority_order = {"high": 0, "medium": 1, "low": 2}
    strength_order = {"high": 0, "medium": 1, "low": 2}
    risks.sort(
        key=lambda item: (
            priority_order[item.priority],
            strength_order[item.evidence_strength],
            item.risk_id,
        )
    )
    high_count = sum(item.priority == "high" for item in risks)
    as_of = str(
        pe_view.get("as_of")
        if pe_view and pe_view.get("as_of")
        else factor_graph.get("as_of", financial_report.get("year", "unknown"))
    )
    return RiskRegister(
        company=company,
        as_of=as_of,
        summary=(
            f"共识别 {len(risks)} 项可追溯风险假设，其中 {high_count} 项为高优先级；"
            "高优先级主要由财报已观察到的盈利质量信号驱动。"
        ),
        risks=risks,
        methodology=[
            "财务信号由结构化财报字段和确定性规则生成。",
            "PE 仅使用已声明均值口径与历史分位进行估值压缩排序。",
            "语料因素只形成待验证关联，不当作已发生事实。",
            "券商利益相关仅按原文免责声明标记来源风险，不推断具体利益冲突。",
        ],
        limitations=[
            "未经 Golden Set 校准前不输出风险发生概率。",
            "排序是人工复核的优先级，不是投资建议或择时信号。",
            "语料图谱需持续补充新公告、行业数据与反例证据。",
            "一般性券商免责声明不等于已确认存在持仓、承销或其他具体利益关系。",
        ],
    )
