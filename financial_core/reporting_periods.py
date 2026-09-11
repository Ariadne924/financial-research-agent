"""Deterministic reporting-period normalization and like-for-like comparison.

The public interface accepts cumulative issuer disclosures and returns comparable
period views.  Callers do not need to know how Q2/Q3/Q4 or second-half values are
derived, and derived metrics retain every source used in the calculation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

_VALID_MONTHS = {3, 6, 9, 12}


@dataclass(frozen=True)
class SourceRef:
    source_path: str
    page: int


@dataclass(frozen=True)
class CumulativeSnapshot:
    """One year-to-date flow disclosure with source locations by metric."""

    year: int
    months: int
    flow_values: Mapping[str, float | None]
    source_path: str
    source_pages: Mapping[str, int]
    point_values: Mapping[str, float | None] = field(default_factory=dict)
    point_source_pages: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.months not in _VALID_MONTHS:
            raise ValueError("累计报告期月数只能是 3、6、9 或 12。")


@dataclass(frozen=True)
class PeriodMetric:
    value: float
    unit: str
    previous: float | None
    yoy_pct: float | None
    formula: str | None
    sources: tuple[SourceRef, ...]


@dataclass(frozen=True)
class PeriodView:
    key: str
    label: str
    span: str
    metrics: Mapping[str, PeriodMetric]


_METRIC_UNITS = {
    "revenue": "CNY",
    "net_income_parent": "CNY",
    "net_income_deducted": "CNY",
    "cfo": "CNY",
    "capex": "CNY",
    "cfi": "CNY",
    "dividends_and_interest_paid": "CNY",
    "cff": "CNY",
    "cash_change": "CNY",
    "ending_cash": "CNY",
    "free_cash_flow": "CNY",
    "cash_realization_ratio": "x",
}


def _source(snapshot: CumulativeSnapshot, metric: str) -> SourceRef | None:
    page = snapshot.source_pages.get(metric)
    if page is None:
        return None
    return SourceRef(snapshot.source_path, page)


def _point_source(snapshot: CumulativeSnapshot, metric: str) -> SourceRef | None:
    page = snapshot.point_source_pages.get(metric)
    if page is None:
        return None
    return SourceRef(snapshot.source_path, page)


def _reported_view(snapshot: CumulativeSnapshot, span: str, label: str) -> PeriodView:
    metrics = {}
    for metric, value in snapshot.flow_values.items():
        source = _source(snapshot, metric)
        if value is None or source is None:
            continue
        metrics[metric] = PeriodMetric(
            value=value,
            unit=_METRIC_UNITS.get(metric, "CNY"),
            previous=None,
            yoy_pct=None,
            formula=None,
            sources=(source,),
        )
    for metric, value in snapshot.point_values.items():
        source = _point_source(snapshot, metric)
        if value is None or source is None:
            continue
        metrics[metric] = PeriodMetric(
            value=value,
            unit=_METRIC_UNITS.get(metric, "CNY"),
            previous=None,
            yoy_pct=None,
            formula=None,
            sources=(source,),
        )
    return PeriodView(
        key=f"{snapshot.year}{span}",
        label=f"{snapshot.year} {label}",
        span=span,
        metrics=metrics,
    )


def _derived_view(
    current: CumulativeSnapshot,
    previous_cumulative: CumulativeSnapshot,
    *,
    span: str,
    label: str,
    current_period_label: str,
    previous_period_label: str,
) -> PeriodView:
    metrics = {}
    common_metrics = current.flow_values.keys() & previous_cumulative.flow_values.keys()
    for metric in sorted(common_metrics):
        current_value = current.flow_values[metric]
        previous_value = previous_cumulative.flow_values[metric]
        current_source = _source(current, metric)
        previous_source = _source(previous_cumulative, metric)
        if (
            current_value is None
            or previous_value is None
            or current_source is None
            or previous_source is None
        ):
            continue
        metrics[metric] = PeriodMetric(
            value=current_value - previous_value,
            unit=_METRIC_UNITS.get(metric, "CNY"),
            previous=None,
            yoy_pct=None,
            formula=f"{current.year}{current_period_label} - {current.year}{previous_period_label}",
            sources=(current_source, previous_source),
        )
    for metric, value in current.point_values.items():
        source = _point_source(current, metric)
        if value is None or source is None:
            continue
        metrics[metric] = PeriodMetric(
            value=value,
            unit=_METRIC_UNITS.get(metric, "CNY"),
            previous=None,
            yoy_pct=None,
            formula=None,
            sources=(source,),
        )
    return PeriodView(
        key=f"{current.year}{span}",
        label=f"{current.year} {label}",
        span=span,
        metrics=metrics,
    )


def _unique_sources(*groups: tuple[SourceRef, ...]) -> tuple[SourceRef, ...]:
    sources = []
    for group in groups:
        for source in group:
            if source not in sources:
                sources.append(source)
    return tuple(sources)


def _with_cash_flow_quality(view: PeriodView) -> PeriodView:
    metrics = dict(view.metrics)
    cfo = metrics.get("cfo")
    capex = metrics.get("capex")
    net_income = metrics.get("net_income_parent")
    if cfo and capex:
        metrics["free_cash_flow"] = PeriodMetric(
            value=cfo.value - capex.value,
            unit="CNY",
            previous=None,
            yoy_pct=None,
            formula="CFO - Capex",
            sources=_unique_sources(cfo.sources, capex.sources),
        )
    if cfo and net_income and net_income.value != 0:
        metrics["cash_realization_ratio"] = PeriodMetric(
            value=cfo.value / net_income.value,
            unit="x",
            previous=None,
            yoy_pct=None,
            formula="CFO / Net income attributable to parent",
            sources=_unique_sources(cfo.sources, net_income.sources),
        )
    return replace(view, metrics=metrics)


def _with_comparatives(views: Mapping[str, PeriodView]) -> list[PeriodView]:
    compared = []
    for key in sorted(views):
        view = views[key]
        year = int(key[:4])
        previous_view = views.get(f"{year - 1}{view.span}")
        metrics = {}
        for metric, value in view.metrics.items():
            previous = previous_view.metrics.get(metric) if previous_view else None
            previous_value = previous.value if previous else None
            yoy_pct = None
            if previous_value not in (None, 0):
                yoy_pct = (value.value - previous_value) / abs(previous_value) * 100
            metrics[metric] = replace(
                value,
                previous=previous_value,
                yoy_pct=yoy_pct,
            )
        compared.append(replace(view, metrics=metrics))
    return compared


def build_period_views(snapshots: Iterable[CumulativeSnapshot]) -> list[PeriodView]:
    """Build reported and derived period views with prior-year comparisons.

    Q1, H1 and FY are reported cumulative periods. Q2/Q3/Q4 are derived by
    subtracting the preceding cumulative disclosure. H2 is derived as FY less H1.
    Flow metrics may be mechanically subtracted. Point-in-time observations are
    carried from the later disclosure unchanged and must never be subtracted.
    """

    by_period: dict[tuple[int, int], CumulativeSnapshot] = {}
    for snapshot in snapshots:
        period = (snapshot.year, snapshot.months)
        if period in by_period:
            raise ValueError(f"累计报告期重复：{snapshot.year} 年 {snapshot.months} 个月。")
        by_period[period] = snapshot

    views: dict[str, PeriodView] = {}
    for (year, months), snapshot in sorted(by_period.items()):
        if months == 3:
            view = _reported_view(snapshot, "Q1", "第一季度")
            views[view.key] = view
        elif months == 6:
            half = _reported_view(snapshot, "H1", "上半年")
            views[half.key] = half
            q1 = by_period.get((year, 3))
            if q1:
                q2 = _derived_view(
                    snapshot,
                    q1,
                    span="Q2",
                    label="第二季度",
                    current_period_label="H1",
                    previous_period_label="Q1",
                )
                views[q2.key] = q2
        elif months == 9:
            half = by_period.get((year, 6))
            if half:
                q3 = _derived_view(
                    snapshot,
                    half,
                    span="Q3",
                    label="第三季度",
                    current_period_label="YTD9",
                    previous_period_label="H1",
                )
                views[q3.key] = q3
        elif months == 12:
            annual = _reported_view(snapshot, "FY", "年度")
            views[annual.key] = annual
            nine_month = by_period.get((year, 9))
            if nine_month:
                q4 = _derived_view(
                    snapshot,
                    nine_month,
                    span="Q4",
                    label="第四季度",
                    current_period_label="FY",
                    previous_period_label="YTD9",
                )
                views[q4.key] = q4
            half = by_period.get((year, 6))
            if half:
                h2 = _derived_view(
                    snapshot,
                    half,
                    span="H2",
                    label="下半年",
                    current_period_label="FY",
                    previous_period_label="H1",
                )
                views[h2.key] = h2

    quality_views = {key: _with_cash_flow_quality(view) for key, view in views.items()}
    return _with_comparatives(quality_views)


__all__ = [
    "CumulativeSnapshot",
    "PeriodMetric",
    "PeriodView",
    "SourceRef",
    "build_period_views",
]
