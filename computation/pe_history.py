"""Historical PE read model with explicit coverage and invalid-period handling."""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from math import isfinite
from pathlib import Path
from statistics import fmean

from config import settings

PE_HISTORY_FILE = settings.DATA_DIR / "market_pe_history.v1.json"


def _date_text(value) -> str:
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    text = str(value).split(" ")[0]
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


def _rank_percentile(values: list[float], current: float) -> float:
    below_or_equal = sum(value <= current for value in values)
    return round(below_or_equal / len(values) * 100, 1)


def _linear_percentile(values: list[float], fraction: float) -> float:
    """Return a linearly interpolated percentile for an already finite sample."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _winsorized_mean(values: list[float], lower: float = 0.05, upper: float = 0.95) -> float:
    """Return an arithmetic mean after clipping both tails at declared quantiles."""
    floor = _linear_percentile(values, lower)
    ceiling = _linear_percentile(values, upper)
    return fmean(min(max(value, floor), ceiling) for value in values)


def _window(rows: list[dict], years: int, as_of: datetime) -> dict:
    cutoff_year = as_of.year - years
    selected = [
        row
        for row in rows
        if datetime.fromisoformat(row["date"]).replace(tzinfo=None).date()
        >= as_of.replace(year=cutoff_year).date()
    ]
    coverage_days = (as_of.date() - datetime.fromisoformat(rows[0]["date"]).date()).days
    available = coverage_days >= years * 365 - 31
    if not available:
        return {
            "available": False,
            "required_years": years,
            "valid_sample_count": len(selected),
            "reason": f"有效历史不足 {years} 年，不展示伪分位。",
        }
    values = [row["pe_ttm"] for row in selected]
    return {
        "available": True,
        "required_years": years,
        "valid_sample_count": len(values),
        "percentile": _rank_percentile(values, rows[-1]["pe_ttm"]),
    }


def build_pe_history(rows: Iterable[dict], source: str) -> dict:
    """Build a point-in-time PE view; only positive finite PE observations are ranked."""
    received = list(rows)
    valid = []
    for row in received:
        value = row.get("pe_ttm")
        try:
            pe = float(value)
        except (TypeError, ValueError):
            continue
        if not isfinite(pe) or pe <= 0:
            continue
        valid.append({"date": _date_text(row["date"]), "pe_ttm": round(pe, 4)})
    valid.sort(key=lambda item: item["date"])
    if not valid:
        raise ValueError("没有正值且有限的 PE(TTM) 样本。")
    values = [row["pe_ttm"] for row in valid]
    current = valid[-1]["pe_ttm"]
    as_of = datetime.fromisoformat(valid[-1]["date"])
    ordered = sorted(values)
    arithmetic_mean = fmean(values)
    winsorized_mean = _winsorized_mean(values)
    return {
        "schema_version": 1,
        "method": "provider_daily_pe_ttm",
        "source": source,
        "as_of": valid[-1]["date"],
        "coverage_start": valid[0]["date"],
        "current_pe_ttm": current,
        "valid_sample_count": len(valid),
        "excluded_sample_count": len(received) - len(valid),
        "reference_pe_mean": round(winsorized_mean, 2),
        "reference_pe_method": "winsorized_mean_5_95",
        "available_period": {
            "label": "现有样本期",
            "percentile": _rank_percentile(values, current),
            "median": round(ordered[len(ordered) // 2], 2),
            "arithmetic_mean": round(arithmetic_mean, 2),
            "winsorized_arithmetic_mean": round(winsorized_mean, 2),
            "winsor_limits": [
                round(_linear_percentile(values, 0.05), 2),
                round(_linear_percentile(values, 0.95), 2),
            ],
            "min": round(ordered[0], 2),
            "max": round(ordered[-1], 2),
        },
        "windows": {key: _window(valid, years, as_of) for key, years in (("3y", 3), ("5y", 5))},
        "series": valid,
        "limitations": [
            "当前数据源为行情供应商日度 PE(TTM)，尚未逐日重建财报披露生效日后的 TTM 净利润。",
            "亏损或 PE 非正值期间不进入正值 PE 分位，单独计入排除样本。",
            "PE 均值采用正值有限样本的 5%/95% 缩尾算术平均；同时保留未缩尾算术平均便于核查。",
            "该均值是历史描述基准，不是自动认定的合理 PE；盈利分母过小时 PE 仍可显著失真。",
            "高历史分位只描述相对位置，不等同于独立的高估结论。",
        ],
    }


def normalize_pe_history_view(view: dict) -> dict:
    """Upgrade a pre-mean PE view at the UI/tool boundary.

    Streamlit can retain a cached return value when an imported helper changes
    but the decorated wrapper itself does not.  This compatibility step keeps
    older cached dictionaries renderable and labels the fallback explicitly.
    """
    upgraded = dict(view)
    period = dict(upgraded.get("available_period", {}))
    reference = upgraded.get("reference_pe_mean")
    method = upgraded.get("reference_pe_method")
    if reference is None:
        candidates = (
            (period.get("winsorized_arithmetic_mean"), "winsorized_mean_5_95"),
            (period.get("arithmetic_mean"), "arithmetic_mean"),
            (period.get("median"), "legacy_median_fallback"),
        )
        reference, method = next(
            ((value, label) for value, label in candidates if value is not None),
            (None, None),
        )
    if reference is None:
        raise ValueError("PE 历史视图缺少均值和中位数，无法构造基准。")
    period.setdefault("arithmetic_mean", reference)
    period.setdefault("winsorized_arithmetic_mean", reference)
    upgraded["available_period"] = period
    upgraded["reference_pe_mean"] = reference
    upgraded["reference_pe_method"] = method or "declared_mean"
    return upgraded


def load_pe_history(path: Path = PE_HISTORY_FILE) -> dict:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("不支持的历史 PE 数据契约。")
    view = normalize_pe_history_view(
        build_pe_history(payload.get("rows", []), source=payload["source"])
    )
    view["cache_generated_at"] = payload.get("generated_at")
    view["transport_verified"] = payload.get("transport_verified")
    if payload.get("transport_verified") is False:
        view["limitations"].append(
            "本次本地缓存更新因机器证书链异常未完成 TLS 验证；比赛提交前应在正常证书环境重新更新并复核抽样值。"
        )
    return view
