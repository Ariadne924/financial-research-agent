"""Accounting-aware financial metric names and ambiguity resolution."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal


@dataclass(frozen=True)
class MetricAlias:
    text: str
    relation: Literal["equivalent", "ambiguous"] = "equivalent"


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str
    canonical_name: str
    statement: Literal["income_statement", "balance_sheet", "cash_flow", "derived"]
    period_nature: Literal["flow", "point_in_time", "ratio"]
    definition: str
    aliases: tuple[MetricAlias, ...]


@dataclass(frozen=True)
class MetricResolution:
    status: Literal["resolved", "ambiguous", "unresolved"]
    metric_id: str | None
    matched_alias: str | None
    candidate_metric_ids: tuple[str, ...]
    reason: str


_IGNORED_CHARACTERS = re.compile(r"[\s\u3000，。！？、；：,.!?;:（）()\[\]【】_-]+")


def _normalize(text: str) -> str:
    return _IGNORED_CHARACTERS.sub("", text).casefold()


class MetricOntology:
    """Resolve user and disclosure language through one stable metric seam."""

    def __init__(self, definitions: tuple[MetricDefinition, ...]) -> None:
        ids = [item.metric_id for item in definitions]
        if len(ids) != len(set(ids)):
            raise ValueError("metric_id must be unique")
        self._definitions = definitions

    def resolve(self, text: str) -> MetricResolution:
        query = _normalize(text)
        matches: list[tuple[int, str, str, str]] = []
        for definition in self._definitions:
            for alias in definition.aliases:
                normalized_alias = _normalize(alias.text)
                if normalized_alias and normalized_alias in query:
                    matches.append(
                        (
                            len(normalized_alias),
                            alias.text,
                            alias.relation,
                            definition.metric_id,
                        )
                    )
        if not matches:
            return MetricResolution(
                status="unresolved",
                metric_id=None,
                matched_alias=None,
                candidate_metric_ids=(),
                reason="未命中受控指标名称或别名。",
            )

        longest = max(item[0] for item in matches)
        strongest = [item for item in matches if item[0] == longest]
        candidate_ids = tuple(sorted({item[3] for item in strongest}))
        aliases = tuple(dict.fromkeys(item[1] for item in strongest))
        all_equivalent = all(item[2] == "equivalent" for item in strongest)
        if len(candidate_ids) == 1 and all_equivalent:
            return MetricResolution(
                status="resolved",
                metric_id=candidate_ids[0],
                matched_alias=aliases[0],
                candidate_metric_ids=candidate_ids,
                reason="命中唯一的受控等价名称。",
            )
        return MetricResolution(
            status="ambiguous",
            metric_id=None,
            matched_alias=aliases[0] if len(aliases) == 1 else None,
            candidate_metric_ids=candidate_ids,
            reason="该表述可能对应多个不等价财务指标，需要补充口径。",
        )

    def definition(self, metric_id: str) -> MetricDefinition | None:
        return next((item for item in self._definitions if item.metric_id == metric_id), None)


def _alias(*terms: str, relation: Literal["equivalent", "ambiguous"] = "equivalent"):
    return tuple(MetricAlias(term, relation) for term in terms)


@lru_cache(maxsize=1)
def default_metric_ontology() -> MetricOntology:
    """Return the small reviewed seed ontology; additions require regression tests."""

    vague_profit = _alias("利润", relation="ambiguous")
    return MetricOntology(
        (
            MetricDefinition(
                metric_id="income.revenue",
                canonical_name="营业收入",
                statement="income_statement",
                period_nature="flow",
                definition="企业在日常活动中形成的经济利益总流入。",
                aliases=_alias("营业收入", "营收", "销售收入", "revenue", "sales"),
            ),
            MetricDefinition(
                metric_id="income.main_business_revenue",
                canonical_name="主营业务收入",
                statement="income_statement",
                period_nature="flow",
                definition=(
                    "企业披露的主营业务范围产生的收入；其范围可能小于营业收入，"
                    "没有口径桥时不得自动并入营业收入。"
                ),
                aliases=_alias("主营业务收入", "主营收入", "main business revenue"),
            ),
            MetricDefinition(
                metric_id="income.gross_profit",
                canonical_name="毛利润",
                statement="income_statement",
                period_nature="flow",
                definition="营业收入扣除营业成本后的金额。",
                aliases=_alias("毛利润", "毛利", "gross profit") + vague_profit,
            ),
            MetricDefinition(
                metric_id="income.operating_profit",
                canonical_name="营业利润",
                statement="income_statement",
                period_nature="flow",
                definition="企业持续经营活动按利润表列报形成的营业利润。",
                aliases=_alias("营业利润", "经营利润", "operating profit") + vague_profit,
            ),
            MetricDefinition(
                metric_id="income.net_profit",
                canonical_name="净利润",
                statement="income_statement",
                period_nature="flow",
                definition="合并利润表中税后净利润，包含归属于母公司和少数股东的部分。",
                aliases=_alias("净利润", "本期利润", "net income") + vague_profit,
            ),
            MetricDefinition(
                metric_id="income.net_profit_attributable_parent",
                canonical_name="归属于母公司所有者的净利润",
                statement="income_statement",
                period_nature="flow",
                definition="合并净利润中归属于母公司普通股股东的部分。",
                aliases=_alias(
                    "归母净利润",
                    "归属于母公司所有者的净利润",
                    "归属于上市公司股东的净利润",
                )
                + vague_profit,
            ),
            MetricDefinition(
                metric_id="income.adjusted_net_profit_attributable_parent",
                canonical_name="扣除非经常性损益后归属于母公司所有者的净利润",
                statement="income_statement",
                period_nature="flow",
                definition="归母净利润扣除按披露口径认定的非经常性损益后的金额。",
                aliases=_alias(
                    "扣非归母净利润",
                    "扣除非经常性损益后的归母净利润",
                    "扣除非经常性损益后归属于上市公司股东的净利润",
                )
                + vague_profit,
            ),
            MetricDefinition(
                metric_id="cash_flow.net_cash_from_operations",
                canonical_name="经营活动产生的现金流量净额",
                statement="cash_flow",
                period_nature="flow",
                definition="现金流量表中经营活动现金流入减去经营活动现金流出的净额。",
                aliases=_alias(
                    "经营活动产生的现金流量净额",
                    "经营现金流",
                    "经营性现金流",
                    "经营现金净流量",
                    "cfo",
                ),
            ),
            MetricDefinition(
                metric_id="cash_flow.free_cash_flow",
                canonical_name="自由现金流",
                statement="derived",
                period_nature="flow",
                definition="按明确公式由经营现金流和资本开支等项目推导的分析指标。",
                aliases=_alias("自由现金流", "free cash flow", "fcf"),
            ),
        )
    )
