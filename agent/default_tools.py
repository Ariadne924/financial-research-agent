"""Adapters from stable project outputs into the agent's allowlisted tool contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, Field

from agent.tool_registry import ToolRegistry, ToolSpec


class SnapshotArgs(BaseModel):
    year: int | None = Field(default=None, ge=2000, le=2100)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_default_registry(
    output_dir: Path,
    *,
    data_dir: Path | None = None,
) -> ToolRegistry:
    registry = ToolRegistry()
    controlled_data_dir = data_dir or output_dir.parent.parent / "data"

    def read_snapshot(arguments):
        path = output_dir / "consolidated.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        reports = data.get("reports", [])
        year = arguments.get("year")
        selected = [item for item in reports if year is None or item.get("year") == year]
        if not selected:
            raise ValueError(f"研究快照中没有 {year} 年数据")
        latest = selected[-1]
        source_path = Path(latest["report"]["path"])
        evidence = []
        for field, item in latest.get("headline_fields", {}).items():
            evidence.append(
                {
                    "id": f"annual-report-{latest['year']}-{field}",
                    "source": source_path.name,
                    "locator": f"第 {item.get('source_page', '?')} 页 · {field}",
                    "excerpt": f"{field}={item.get('value')} {item.get('unit', '')}",
                    "sha256": _sha256(source_path) if source_path.exists() else None,
                }
            )
        segments = latest.get("segments", [])
        if segments:
            pages = sorted(
                {item.get("source_page") for item in segments if item.get("source_page")}
            )
            page_text = "、".join(str(page) for page in pages) or "?"
            evidence.append(
                {
                    "id": f"annual-report-{latest['year']}-segments",
                    "source": source_path.name,
                    "locator": f"第 {page_text} 页 · 分部数据",
                    "excerpt": "；".join(
                        f"{item.get('name')}={item.get('revenue')} {item.get('unit', '')}"
                        for item in segments
                    ),
                    "sha256": _sha256(source_path) if source_path.exists() else None,
                }
            )
        headline = latest.get("headline_fields", {})
        net_profit = headline.get("net_profit_attr", {})
        summary = (
            f"{latest['year']} 年归母净利润为 {net_profit.get('value')} "
            f"{net_profit.get('unit', '')}。"
        )
        return {
            "output": {
                "summary": summary,
                "year": latest["year"],
                "headline_fields": headline,
                "segments": latest.get("segments", []),
                "calculations": latest.get("calc", {}),
            },
            "evidence": evidence,
        }

    def read_valuation(_arguments):
        path = output_dir / "valuation.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        summary = data.get("verdict") or data.get("summary") or "估值计算产物已读取。"
        return {
            "output": {"summary": summary, "valuation": data},
            "evidence": [
                {
                    "id": "valuation-model-output",
                    "source": path.name,
                    "locator": "确定性估值计算产物",
                    "excerpt": str(summary),
                    "sha256": _sha256(path),
                }
            ],
        }

    def read_dcf(_arguments):
        path = output_dir / "dcf.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        base = data["scenarios"]["base"]
        base_value = base["bridge"]["value_per_share"]
        summary = (
            f"FCFF DCF 状态为 {data['status']}，WACC 为 {data['wacc']['value']:.2%}，"
            f"中性情景程序化股权价值为 {base_value:.2f} 元/股；"
            "该结果仅用于透明估值核查，不构成投资建议。"
        )
        evidence = [
            {
                "id": "dcf-model-output",
                "source": path.name,
                "locator": "确定性 FCFF、WACC、终值、估值桥与敏感性产物",
                "excerpt": summary,
                "sha256": _sha256(path),
            }
        ]
        for source in data.get("source_ledger", []):
            evidence.append(
                {
                    "id": source["id"],
                    "source": source.get("label") or source.get("path") or source["id"],
                    "locator": (
                        f"第 {source['page']} 页"
                        if source.get("page")
                        else source.get("url") or source.get("as_of") or "来源账本"
                    ),
                    "excerpt": (
                        f"classification={source.get('classification') or source.get('evidence_label')}; "
                        f"confidence={source.get('confidence')}"
                    ),
                }
            )
        return {
            "output": {
                "summary": summary,
                "facts": data["historical_basis"],
                "assumption_checks": data["assumption_checks"],
                "wacc": data["wacc"],
                "scenarios": data["scenarios"],
                "sensitivity": data["sensitivity"],
                "qa": data["qa"],
                "scope": data["scope"],
            },
            "evidence": evidence,
        }

    def read_shareholders(_arguments):
        path = controlled_data_dir / "shareholders.v1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        control = data.get("control", {})
        source = control.get("evidence", {})
        evidence = [
            {
                "id": "shareholders-control",
                "source": Path(source.get("path", path.name)).name,
                "locator": f"第 {source.get('page', '?')} 页 · 控制权",
                "excerpt": (
                    f"state_controlled={control.get('state_controlled')}; "
                    f"chain={control.get('chain', '')}"
                ),
                "sha256": _sha256(path),
            }
        ]
        for snapshot in data.get("snapshots", []):
            snapshot_source = snapshot.get("source", {})
            pages = snapshot_source.get("pages", [])
            page_text = "、".join(str(item) for item in pages) or "?"
            evidence.append(
                {
                    "id": f"shareholders-{snapshot.get('period')}",
                    "source": Path(snapshot_source.get("path", path.name)).name,
                    "locator": f"第 {page_text} 页 · 前十大股东",
                    "excerpt": f"as_of={snapshot.get('as_of')}",
                    "sha256": _sha256(path),
                }
            )
        return {
            "output": {
                "summary": "已读取控制权、北向资金、机构变动与质押结构。",
                "shareholders": data,
            },
            "evidence": evidence,
        }

    def read_subsidiary_profit(_arguments):
        path = controlled_data_dir / "subsidiary_profit.v1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        source = data.get("source", {})
        return {
            "output": {
                "summary": "已读取主要子公司收入、净利润、性质与补贴披露。",
                "subsidiary_profit": data,
            },
            "evidence": [
                {
                    "id": f"subsidiary-profit-{data.get('period', 'unknown')}",
                    "source": Path(source.get("path", path.name)).name,
                    "locator": f"第 {source.get('page', '?')} 页 · 主要子公司",
                    "excerpt": f"rows={len(data.get('rows', []))}",
                    "sha256": _sha256(path),
                }
            ],
        }

    def read_news(_arguments):
        path = controlled_data_dir / "news_feed.v1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("items", [])
        evidence = [
            {
                "id": f"news-{index + 1}",
                "source": item.get("source", "权威媒体"),
                "locator": item.get("url", "新闻元数据"),
                "excerpt": item.get("summary") or item.get("title"),
                "sha256": _sha256(path),
            }
            for index, item in enumerate(items)
        ]
        return {
            "output": {
                "summary": f"已读取 {len(items)} 条权威媒体元数据。",
                "news": data,
            },
            "evidence": evidence,
        }

    registry.register(
        ToolSpec(
            name="read_research_snapshot",
            description="读取由公司财报提取并复算的结构化研究快照，可指定 year。",
            input_model=SnapshotArgs,
        ),
        read_snapshot,
    )
    registry.register(
        ToolSpec(name="read_valuation", description="读取自主估值、历史 PE 与敏感性结果。"),
        read_valuation,
    )
    registry.register(
        ToolSpec(
            name="read_dcf",
            description=(
                "读取确定性 FCFF DCF：假设一致性、WACC、逐年折现、三情景、"
                "5×5 敏感性与来源账本；不处理 GARCH、择时或风险预警。"
            ),
        ),
        read_dcf,
    )
    registry.register(
        ToolSpec(
            name="read_shareholders",
            description=(
                "读取控制权、国有持股、北向代理持仓、机构变动和质押结构。"
            ),
        ),
        read_shareholders,
    )
    registry.register(
        ToolSpec(
            name="read_subsidiary_profit",
            description="读取主要子公司的收入、净利润、公司性质与补贴披露。",
        ),
        read_subsidiary_profit,
    )
    registry.register(
        ToolSpec(
            name="read_news",
            description="读取权威媒体白名单新闻的标题、时间、摘要和原文链接。",
        ),
        read_news,
    )
    return registry
