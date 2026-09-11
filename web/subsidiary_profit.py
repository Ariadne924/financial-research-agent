"""Typed subsidiary-profit disclosure view; no artificial group reconciliation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from config import settings

DEFAULT_PATH = settings.DATA_DIR / "subsidiary_profit.v1.json"


@dataclass(frozen=True)
class SubsidiaryRow:
    name: str
    ownership_pct: float | None
    business: str
    revenue_10000: float | None
    net_profit_10000: float | None
    nature: str
    nature_basis: str
    subsidy_10000: float | None


@dataclass(frozen=True)
class SubsidiaryProfitView:
    schema_version: int
    period: str
    listed_company_nature: str
    reconciliation_status: str
    group_unallocated_subsidy_10000: float | None
    source_path: str
    source_page: int
    rows: tuple[SubsidiaryRow, ...]


@dataclass(frozen=True)
class SubsidiaryTreemapNode:
    name: str
    business: str
    area_10000: float
    net_profit_10000: float
    direction: str
    ownership_pct: float | None
    nature: str


def load_subsidiary_profit(path: Path = DEFAULT_PATH) -> SubsidiaryProfitView:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("不支持的子公司利润数据契约。")
    rows = tuple(SubsidiaryRow(**row) for row in payload["rows"])
    return SubsidiaryProfitView(
        schema_version=1,
        period=payload["period"],
        listed_company_nature=payload["listed_company_nature"],
        reconciliation_status=payload["reconciliation_status"],
        group_unallocated_subsidy_10000=payload.get("group_unallocated_subsidy_10000"),
        source_path=payload["source"]["path"],
        source_page=payload["source"]["page"],
        rows=rows,
    )


def subsidiary_treemap_nodes(view: SubsidiaryProfitView) -> tuple[SubsidiaryTreemapNode, ...]:
    """Map disclosed signed profits to positive treemap areas without losing direction."""
    return tuple(
        SubsidiaryTreemapNode(
            name=row.name,
            business=row.business,
            area_10000=abs(row.net_profit_10000),
            net_profit_10000=row.net_profit_10000,
            direction="profit" if row.net_profit_10000 > 0 else "loss",
            ownership_pct=row.ownership_pct,
            nature=row.nature,
        )
        for row in view.rows
        if row.net_profit_10000 not in (None, 0)
    )
