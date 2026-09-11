"""Mandatory fundamental-analysis dimensions and their evaluation contract.

The benchmark is not a fixed tool workflow.  It defines the directions that a
research run must explicitly consider before the agent may explore additional
questions.  Tool choice and ordering remain agent-owned.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class BenchmarkStatus(StrEnum):
    """Terminal status of one mandatory research direction."""

    SATISFIED = "satisfied"
    CONCERN = "concern"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class BenchmarkDimension(BaseModel):
    """One auditable direction that every fundamental run must consider."""

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    question: str = Field(min_length=1)
    metric_ids: list[str] = Field(default_factory=list)
    evidence_expectation: str = Field(min_length=1)


class BenchmarkProfile(BaseModel):
    """Versioned set of mandatory directions for a research domain."""

    schema_version: Literal[1] = 1
    benchmark_id: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    dimensions: list[BenchmarkDimension] = Field(min_length=1)
    source_basis: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_dimensions(self):
        dimension_ids = [item.id for item in self.dimensions]
        if len(dimension_ids) != len(set(dimension_ids)):
            raise ValueError("benchmark dimension ids must be unique")
        return self


class BenchmarkDeclaration(BaseModel):
    """Agent's observable disposition of one benchmark direction."""

    dimension_id: str = Field(min_length=1)
    status: BenchmarkStatus
    reason: str = Field(min_length=4)
    evidence_ids: list[str] = Field(default_factory=list)


class BenchmarkAssessment(BaseModel):
    """Deterministic judgement of coverage, support and extension readiness."""

    benchmark_id: str
    declarations: list[BenchmarkDeclaration]
    dimension_labels: dict[str, str] = Field(default_factory=dict)
    coverage_rate: float = Field(ge=0.0, le=1.0)
    coverage_complete: bool
    evidence_complete: bool
    full_conclusion_allowed: bool
    free_extension_allowed: bool
    unchecked_dimensions: list[str] = Field(default_factory=list)
    unknown_dimensions: list[str] = Field(default_factory=list)
    unsupported_dimensions: list[str] = Field(default_factory=list)
    invalid_evidence_ids: list[str] = Field(default_factory=list)
    duplicate_dimensions: list[str] = Field(default_factory=list)
    unexpected_dimensions: list[str] = Field(default_factory=list)


_DIMENSIONS = (
    BenchmarkDimension(
        id="scope_and_source_quality",
        label="口径与来源质量",
        question="标的、期间、币种、单位、合并口径、来源层级和数据时点是否明确？",
        metric_ids=[
            "reporting_period",
            "consolidation_scope",
            "currency_and_unit",
            "audit_opinion",
            "restatement_or_policy_change",
        ],
        evidence_expectation="公司披露优先；记录报告期、页码、审计意见及口径变化。",
    ),
    BenchmarkDimension(
        id="business_and_industry",
        label="业务与行业驱动",
        question="收入和利润来自哪些业务，行业规模、竞争结构与量价驱动是什么？",
        metric_ids=[
            "revenue_mix",
            "gross_profit_mix",
            "market_share",
            "price_volume_mix",
            "customer_concentration",
            "capacity_and_utilization",
        ],
        evidence_expectation="业务分部、产品/地区披露、行业一手材料和公司经营讨论。",
    ),
    BenchmarkDimension(
        id="growth_and_profitability",
        label="增长与盈利能力",
        question="增长来自哪里，利润率和股东回报是否改善，能否与历史和同业比较？",
        metric_ids=[
            "revenue_growth",
            "gross_margin",
            "operating_margin",
            "net_margin",
            "eps_growth",
            "roe",
            "roa",
            "roic",
            "dupont_components",
        ],
        evidence_expectation="至少使用可比期间财报；重要判断同时给出趋势或同业基准。",
    ),
    BenchmarkDimension(
        id="operating_efficiency",
        label="营运效率",
        question="存货、应收、应付和资产使用效率如何变化，是否占用更多营运资金？",
        metric_ids=[
            "inventory_days",
            "receivable_days",
            "payable_days",
            "cash_conversion_cycle",
            "working_capital_turnover",
            "fixed_asset_turnover",
            "total_asset_turnover",
        ],
        evidence_expectation="资产负债表、利润表及附注中的应收、存货、应付和资产数据。",
    ),
    BenchmarkDimension(
        id="earnings_and_cash_quality",
        label="盈利与现金流质量",
        question="利润是否可持续并转化为现金，非经常损益、应计项目或补贴是否扭曲结果？",
        metric_ids=[
            "operating_cash_flow_to_net_income",
            "free_cash_flow",
            "accrual_ratio",
            "recurring_earnings_share",
            "non_recurring_items",
            "subsidy_dependence",
            "impairment_and_writeoffs",
        ],
        evidence_expectation="利润表、现金流量表、非经常性损益和关键会计估计附注。",
    ),
    BenchmarkDimension(
        id="balance_sheet_and_funding",
        label="资产负债与融资韧性",
        question="短期流动性、长期偿债、融资期限和潜在稀释是否可承受？",
        metric_ids=[
            "current_ratio",
            "quick_ratio",
            "cash_ratio",
            "debt_to_assets",
            "net_debt_to_ebitda",
            "interest_coverage",
            "debt_maturity",
            "contingent_liabilities",
        ],
        evidence_expectation="资产负债表、借款/债券附注、担保承诺及融资公告。",
    ),
    BenchmarkDimension(
        id="capital_allocation_and_returns",
        label="资本配置与回报",
        question="资本开支、并购、分红和融资是否创造高于资本成本的回报？",
        metric_ids=[
            "capex_to_revenue",
            "capex_to_depreciation",
            "roic",
            "roic_minus_wacc",
            "dividend_payout",
            "share_issuance_or_buyback",
            "acquisition_returns",
        ],
        evidence_expectation="现金流、在建工程、募集资金、并购和利润分配披露。",
    ),
    BenchmarkDimension(
        id="valuation_and_expectations",
        label="估值与市场隐含预期",
        question="当前价格对应什么盈利和增长预期，估值方法是否适用并经过敏感性核验？",
        metric_ids=[
            "pe",
            "pb",
            "ps",
            "ev_to_ebitda",
            "free_cash_flow_yield",
            "historical_valuation_percentile",
            "dcf_value_range",
            "dcf_implied_growth",
        ],
        evidence_expectation="市场数据须带时点；盈利口径、可比公司和DCF假设必须可核查。",
    ),
    BenchmarkDimension(
        id="governance_ownership_and_conflicts",
        label="治理、股权与利益冲突",
        question="控制权、质押、关联交易、管理层激励和研究来源利益关系是否影响判断？",
        metric_ids=[
            "controller_ownership",
            "state_owned_shareholding",
            "share_pledge_ratio",
            "insider_changes",
            "related_party_transactions",
            "institution_affiliation",
            "analyst_forecast_error",
        ],
        evidence_expectation="股东、质押、治理、关联交易及机构关联的独立证据。",
    ),
    BenchmarkDimension(
        id="risks_counterevidence_and_gaps",
        label="风险、反证与缺口",
        question="主要风险如何传导，什么证据支持或反驳结论，缺什么数据会改变判断？",
        metric_ids=[
            "risk_driver",
            "transmission_mechanism",
            "affected_financial_metric",
            "leading_indicator",
            "falsifier",
            "contradictory_evidence",
            "evidence_gap",
        ],
        evidence_expectation="每项重要推论给出机制、可观察指标、反证条件和缺口。",
    ),
)


class FundamentalBenchmark:
    """Deep module exposing one profile builder and one deterministic assessor."""

    benchmark_id = "fundamental-analysis-2026-v1"

    def profile_for(self, domain: str) -> BenchmarkProfile:
        """Return mandatory directions; domain changes emphasis, not coverage."""
        normalized = domain.strip() or "general"
        return BenchmarkProfile(
            benchmark_id=self.benchmark_id,
            domain=normalized,
            dimensions=list(_DIMENSIONS),
            source_basis=[
                "CSRC annual-report disclosure format effective 2025-07-01",
                "CSRC 2025 annual financial reporting regulatory report (2026-08-14)",
                "CFA Program 2026 Financial Analysis Techniques",
                "CFA Program 2026 Financial Reporting Quality",
                "CFA Program 2026 Industry and Competitive Analysis",
                "CFA Program 2026 Capital Investments and Capital Allocation",
                "CFA Program 2026 Market-Based Valuation",
            ],
        )

    def assess(
        self,
        profile: BenchmarkProfile,
        declarations: list[BenchmarkDeclaration],
        available_evidence_ids: set[str],
    ) -> BenchmarkAssessment:
        """Assess observable coverage without prescribing tool order or reasoning text."""
        expected = [item.id for item in profile.dimensions]
        expected_set = set(expected)
        counts: dict[str, int] = {}
        for item in declarations:
            counts[item.dimension_id] = counts.get(item.dimension_id, 0) + 1
        duplicate_dimensions = sorted(
            dimension_id for dimension_id, count in counts.items() if count > 1
        )
        unexpected_dimensions = sorted(set(counts).difference(expected_set))
        by_id = {item.dimension_id: item for item in declarations}
        declared_expected = expected_set.intersection(by_id)
        unchecked = [item for item in expected if item not in declared_expected]
        invalid_evidence = sorted(
            {
                evidence_id
                for declaration in declarations
                for evidence_id in declaration.evidence_ids
                if evidence_id not in available_evidence_ids
            }
        )
        unsupported = []
        for dimension_id in expected:
            declaration = by_id.get(dimension_id)
            if declaration is None:
                continue
            if declaration.status in {
                BenchmarkStatus.SATISFIED,
                BenchmarkStatus.CONCERN,
            }:
                valid_ids = set(declaration.evidence_ids).intersection(available_evidence_ids)
                if not valid_ids:
                    unsupported.append(dimension_id)
        unknown = [
            item
            for item in expected
            if item in by_id and by_id[item].status == BenchmarkStatus.UNKNOWN
        ]
        coverage_rate = len(declared_expected) / len(expected) if expected else 1.0
        coverage_complete = not unchecked
        evidence_complete = not (
            invalid_evidence or unsupported or duplicate_dimensions or unexpected_dimensions
        )
        return BenchmarkAssessment(
            benchmark_id=profile.benchmark_id,
            declarations=[item for item in declarations if item.dimension_id in expected_set],
            dimension_labels={item.id: item.label for item in profile.dimensions},
            coverage_rate=round(coverage_rate, 6),
            coverage_complete=coverage_complete,
            evidence_complete=evidence_complete,
            full_conclusion_allowed=(coverage_complete and evidence_complete and not unknown),
            free_extension_allowed=coverage_complete,
            unchecked_dimensions=unchecked,
            unknown_dimensions=unknown,
            unsupported_dimensions=unsupported,
            invalid_evidence_ids=invalid_evidence,
            duplicate_dimensions=duplicate_dimensions,
            unexpected_dimensions=unexpected_dimensions,
        )
