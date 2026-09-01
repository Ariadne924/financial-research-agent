"""Historical PE read model with explicit coverage and invalid-period handling."""
from __future__ import annotations

from datetime import datetime
import json
from math import isfinite
from pathlib import Path
from typing import Iterable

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
    return {
        "schema_version": 1,
        "method": "provider_daily_pe_ttm",
        "source": source,
        "as_of": valid[-1]["date"],
        "coverage_start": valid[0]["date"],
        "current_pe_ttm": current,
        "valid_sample_count": len(valid),
        "excluded_sample_count": len(received) - len(valid),
        "available_period": {
            "label": "现有样本期",
            "percentile": _rank_percentile(values, current),
            "median": round(ordered[len(ordered) // 2], 2),
            "min": round(ordered[0], 2),
            "max": round(ordered[-1], 2),
        },
        "windows": {key: _window(valid, years, as_of) for key, years in (("3y", 3), ("5y", 5))},
        "series": valid,
        "limitations": [
            "当前数据源为行情供应商日度 PE(TTM)，尚未逐日重建财报披露生效日后的 TTM 净利润。",
            "亏损或 PE 非正值期间不进入正值 PE 分位，单独计入排除样本。",
            "高历史分位只描述相对位置，不等同于独立的高估结论。",
        ],
    }


def load_pe_history(path: Path = PE_HISTORY_FILE) -> dict:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("不支持的历史 PE 数据契约。")
    view = build_pe_history(payload.get("rows", []), source=payload["source"])
    view["cache_generated_at"] = payload.get("generated_at")
    view["transport_verified"] = payload.get("transport_verified")
    if payload.get("transport_verified") is False:
        view["limitations"].append(
            "本次本地缓存更新因机器证书链异常未完成 TLS 验证；比赛提交前应在正常证书环境重新更新并复核抽样值。"
        )
    return view
