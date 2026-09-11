"""Adapters from stable project outputs into the agent's allowlisted tool contract."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from pydantic import AliasChoices, BaseModel, Field

from agent.rating_workflow import RatingCredibilityWorkflow
from agent.risk_agent import build_risk_register
from agent.tool_registry import ToolRegistry, ToolSpec
from computation.pe_history import load_pe_history
from financial_core.calculations import financial_ratio
from tools.corpus_retrieval import CorpusIndex
from tools.evidence_compiler import EvidenceCompiler, EvidenceRequest
from tools.rating_fact_store import RatingFactStore
from web.research_graph import load_research_graph


class SnapshotArgs(BaseModel):
    year: int | None = Field(default=None, ge=2000, le=2100)


class RelationshipNetworkArgs(BaseModel):
    question: str = Field(
        min_length=4,
        max_length=2000,
        validation_alias=AliasChoices("question", "research_question", "query"),
    )
    max_nodes: int = Field(default=20, ge=2, le=20)


class CorpusSearchArgs(BaseModel):
    query: str = Field(
        min_length=2,
        max_length=1000,
        validation_alias=AliasChoices("query", "question", "research_question"),
    )
    top_k: int = Field(default=5, ge=1, le=20)
    issuer: str | None = None
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    source_types: list[str] = Field(default_factory=list)
    required_source_types: list[str] = Field(default_factory=list)


class RatingCredibilityArgs(BaseModel):
    question: str = Field(min_length=4, max_length=2000)
    institution_name: str | None = None
    ticker: str | None = None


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

    def assess_rating_credibility(arguments):
        path = controlled_data_dir / "rating_facts.v1.duckdb"
        if not path.is_file():
            raise FileNotFoundError("缺少 data/rating_facts.v1.duckdb；请先构建评级事实库。")
        store = RatingFactStore(path)
        query = store.infer_query(
            arguments["question"],
            institution_name=arguments.get("institution_name"),
            ticker=arguments.get("ticker"),
        )
        assessment = RatingCredibilityWorkflow(store).run(query)
        refs = [
            *assessment.rating.evidence,
            *assessment.holding.evidence,
            *assessment.business_involvement.evidence,
            *assessment.rating_history.evidence,
            *assessment.forecast_accuracy.evidence,
            *assessment.assumption_source.evidence,
        ]
        unique = {item.source_id: item for item in refs}
        return {
            "output": {
                "summary": assessment.conclusion,
                "summary_kind": "inference",
                "summary_falsifier": "补充持股、业务关系或历史预测证据后应重新执行核验链。",
                "rating_credibility_assessment": assessment.model_dump(mode="json"),
            },
            "evidence": [
                {
                    "id": item.source_id,
                    "source": item.document,
                    "locator": item.location,
                    "excerpt": item.value,
                    "sha256": item.sha256,
                }
                for item in unique.values()
            ],
        }

    def search_corpus(arguments):
        index_path = controlled_data_dir / "corpus_index.v2.json"
        if not index_path.is_file():
            index_path = controlled_data_dir / "corpus_index.v1.json"
        if not index_path.is_file():
            raise FileNotFoundError("缺少受控语料索引；请先运行 .\\dev.ps1 corpus-index。")
        index = CorpusIndex.load(index_path, controlled_data_dir)
        request = CorpusSearchArgs.model_validate(arguments)
        bundle = EvidenceCompiler(index).compile(
            EvidenceRequest(
                question=request.query,
                max_evidence=request.top_k,
                candidate_pool_size=min(20, max(6, request.top_k * 3)),
                issuer=request.issuer,
                period_year=request.period_year,
                source_types=tuple(request.source_types),
                required_source_types=tuple(request.required_source_types),
            )
        )
        evidence = [item.evidence.model_dump(mode="json") for item in bundle.items]
        search_compat = {
            "query": bundle.question,
            "corpus_fingerprint": bundle.corpus_fingerprint,
            "retrieval_method": "multi-route+extractive-evidence-compiler-v1",
            "hits": [
                {
                    "chunk_id": item.evidence.id.removeprefix("rag-"),
                    "element_id": item.evidence.element_id,
                    "document_id": item.evidence.document_id,
                    "source_path": item.evidence.source,
                    "source_type": item.evidence.source_type,
                    "locator": item.evidence.locator,
                    "excerpt": item.evidence.excerpt,
                    "document_sha256": item.evidence.sha256,
                    "content_sha256": item.evidence.content_sha256,
                    "rerank_score": item.rerank_score,
                    "retrieval_routes": list(item.retrieval_routes),
                }
                for item in bundle.items
            ],
            "status": bundle.status,
            "missing_source_types": list(bundle.missing_source_types),
            "no_answer": bundle.status == "no_answer",
            "gap_reason": bundle.gap_reason,
        }
        summary = (
            bundle.gap_reason
            if bundle.status == "no_answer"
            else (
                f"证据编译器保留 {len(bundle.items)} 个可定位原文片段；"
                f"最高相关证据为 {bundle.items[0].evidence.source} "
                f"{bundle.items[0].evidence.locator}。"
            )
        )
        return {
            "output": {
                "summary": summary,
                "summary_kind": "fact",
                "search": search_compat,
                "evidence_bundle": bundle.model_dump(mode="json"),
            },
            "evidence": evidence,
        }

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
                "gross_margins": latest.get("gross_margins", []),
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
        summary = "已读取控制权、北向资金、机构变动与质押结构。"
        summary_kind = "fact"
        summary_falsifier = None
        pledge_metrics = None
        snapshots = data.get("snapshots", [])
        if snapshots:
            latest = snapshots[-1]
            holders = latest.get("holders", [])
            controller = next(
                (item for item in holders if item.get("category") == "controlling_private"),
                None,
            )
            control_group = [
                item
                for item in holders
                if item.get("category") in {"controlling_private", "concert_private"}
            ]
            if controller and controller.get("shares") and data.get("share_capital"):
                controller_pledged_pct = (
                    financial_ratio(
                        float(controller.get("pledged_shares", 0)),
                        float(controller["shares"]),
                        "controlling_holder_shares",
                    )
                    * 100
                )
                group_pledged = sum(float(item.get("pledged_shares", 0)) for item in control_group)
                group_pledged_pct_total = (
                    financial_ratio(
                        group_pledged,
                        float(data["share_capital"]),
                        "share_capital",
                    )
                    * 100
                )
                risk_level = (
                    "高"
                    if controller_pledged_pct >= 50 or group_pledged_pct_total >= 10
                    else (
                        "中"
                        if controller_pledged_pct >= 30 or group_pledged_pct_total >= 5
                        else "低"
                    )
                )
                pledge_metrics = {
                    "period": latest.get("period"),
                    "controlling_holder_pledged_pct": round(controller_pledged_pct, 1),
                    "controlling_group_pledged_pct_total_capital": round(
                        group_pledged_pct_total, 2
                    ),
                    "risk_level": risk_level,
                    "probability": "not_estimated",
                }
                summary = (
                    f"{latest.get('period', '最新一期')}：控股股东质押其持股"
                    f"{controller_pledged_pct:.1f}%，控制人集团合计质押占总股本"
                    f"{group_pledged_pct_total:.2f}%，属于{risk_level}等压力暴露；"
                    "报告未披露质押价格或平仓线，不能估算爆仓概率。"
                )
                summary_kind = "inference"
                summary_falsifier = (
                    "若后续公告披露新增或解除质押、补充担保、质押价格或平仓线，"
                    "应重算压力暴露并更新风险等级。"
                )
        output = {
            "summary": summary,
            "summary_kind": summary_kind,
            "shareholders": data,
        }
        if summary_falsifier:
            output["summary_falsifier"] = summary_falsifier
        if pledge_metrics:
            output["pledge_metrics"] = pledge_metrics
        return {
            "output": {
                **output,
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

    def read_relationship_network(arguments):
        path = controlled_data_dir / "research_graph.v1.json"
        graph = load_research_graph(path)
        view = graph.query(
            arguments["question"],
            max_nodes=arguments.get("max_nodes", 20),
        )
        evidence = []
        disclosures = []
        for evidence_id, ref in view.evidence.items():
            evidence_path = controlled_data_dir / ref.path
            locator = f"第 {ref.page} 页" if ref.page else f"章节：{ref.locator}"
            evidence.append(
                {
                    "id": evidence_id,
                    "source": ref.title or evidence_path.name,
                    "locator": locator,
                    "excerpt": (
                        f"publisher={ref.publisher or 'unknown'}; "
                        f"evidence={ref.evidence_label}; confidence={ref.confidence}"
                    ),
                    "sha256": _sha256(evidence_path) if evidence_path.is_file() else None,
                }
            )
            if ref.interest_status != "not_applicable":
                disclosures.append(
                    {
                        "evidence_id": evidence_id,
                        "publisher": ref.publisher,
                        "status": ref.interest_status,
                        "disclosure": ref.interest_disclosure,
                    }
                )
        return {
            "output": {
                "summary": (
                    f"已从受控语料返回 {len(view.nodes)} 个节点、{len(view.edges)} 条"
                    "可证伪传导关系。"
                ),
                "summary_kind": "inference",
                "summary_falsifier": "若后续原始披露否定关键边的机制或监测指标，关系链应更新。",
                "relationship_network": {
                    "schema_version": graph.schema_version,
                    "question": view.question,
                    "matched_node_ids": list(view.matched_node_ids),
                    "nodes": [asdict(item) for item in view.nodes],
                    "edges": [asdict(item) for item in view.edges],
                    "source_disclosures": disclosures,
                },
            },
            "evidence": evidence,
        }

    def read_risk_register(_arguments):
        consolidated_path = output_dir / "consolidated.json"
        graph_path = controlled_data_dir / "research_graph.v1.json"
        pe_path = controlled_data_dir / "market_pe_history.v1.json"
        consolidated = json.loads(consolidated_path.read_text(encoding="utf-8"))
        reports = consolidated.get("reports", [])
        if not reports:
            raise ValueError("研究快照中没有可用财报。")
        latest = max(reports, key=lambda item: item["year"])
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
        pe_view = load_pe_history(pe_path)
        register = build_risk_register(
            latest,
            graph,
            pe_view,
            company=graph.get("company", "云南锗业"),
        )
        benchmark_path = output_dir / "risk_model_benchmark.json"
        model_benchmark = None
        if benchmark_path.is_file():
            benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
            model_benchmark = {
                "artifact_status": (
                    "current"
                    if benchmark.get("source_sha256") == _sha256(consolidated_path)
                    else "stale"
                ),
                "report": benchmark,
            }

        evidence = []
        source_path = Path(latest["report"]["path"])
        used_ids = {evidence_id for risk in register.risks for evidence_id in risk.evidence_ids}
        for field, item in latest.get("headline_fields", {}).items():
            evidence_id = f"annual-report-{latest['year']}-{field}"
            if evidence_id not in used_ids:
                continue
            evidence.append(
                {
                    "id": evidence_id,
                    "source": source_path.name,
                    "locator": f"第 {item.get('source_page', '?')} 页 · {field}",
                    "excerpt": f"{field}={item.get('value')} {item.get('unit', '')}",
                    "sha256": _sha256(source_path) if source_path.exists() else None,
                }
            )
        graph_evidence = {item["id"]: item for item in graph.get("evidence", [])}
        for evidence_id in sorted(used_ids.intersection(graph_evidence)):
            item = graph_evidence[evidence_id]
            evidence_path = controlled_data_dir / item.get("path", "")
            locator = (
                f"第 {item['page']} 页" if item.get("page") else item.get("locator", "语料图谱来源")
            )
            evidence.append(
                {
                    "id": evidence_id,
                    "source": item.get("title") or evidence_path.name,
                    "locator": locator,
                    "excerpt": f"reliability={item.get('reliability', 'unknown')}",
                    "sha256": _sha256(evidence_path) if evidence_path.is_file() else None,
                }
            )
        if "market-pe-history" in used_ids:
            evidence.append(
                {
                    "id": "market-pe-history",
                    "source": pe_path.name,
                    "locator": (
                        f"{pe_view['coverage_start']} 至 {pe_view['as_of']} · "
                        f"{pe_view['reference_pe_method']}"
                    ),
                    "excerpt": (
                        f"current={pe_view['current_pe_ttm']}x; "
                        f"mean={pe_view['reference_pe_mean']}x"
                    ),
                    "sha256": _sha256(pe_path),
                }
            )
        return {
            "output": {
                "summary": register.summary,
                "summary_kind": "inference",
                "summary_falsifier": (
                    "若后续财报的扣非利润与经营现金流同步改善，"
                    "且语料因素未传导至公司经营，则应下调风险优先级。"
                ),
                "risk_register": register.model_dump(mode="json"),
                "model_benchmark": model_benchmark,
            },
            "evidence": evidence,
        }

    registry.register(
        ToolSpec(
            name="assess_rating_credibility",
            description=(
                "按不可跳步的固定核验链检查机构评级：实体消歧、评级、关联主体持股、"
                "业务关系、历史评级、预测误差、假设来源与Validator；缺失事实返回unknown。"
            ),
            input_model=RatingCredibilityArgs,
        ),
        assess_rating_credibility,
    )
    registry.register(
        ToolSpec(
            name="search_corpus",
            description=(
                "在版本化受控语料中检索正文与表格；可声明跨文档必需来源类型，"
                "返回页码/工作表/单元格定位与内容哈希，证据不完整时返回部分完成。"
            ),
            input_model=CorpusSearchArgs,
        ),
        search_corpus,
    )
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
            description=("读取控制权、国有持股、北向代理持仓、机构变动和质押结构。"),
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
    registry.register(
        ToolSpec(
            name="read_risk_register",
            description=(
                "读取财报确定性风险信号、PE 均值基准与语料因素关联；"
                "区分已观察事实和待验证关联，不输出未校准风险概率。"
            ),
        ),
        read_risk_register,
    )
    registry.register(
        ToolSpec(
            name="read_relationship_network",
            description=(
                "按研究问题读取证据→业务→风险→估值的传导子图；"
                "返回机制、受影响指标、反证条件与来源利益披露。"
            ),
            input_model=RelationshipNetworkArgs,
        ),
        read_relationship_network,
    )
    return registry
