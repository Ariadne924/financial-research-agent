# -*- coding: utf-8 -*-
"""金融投研智能体 · Web 前端（Streamlit）。

运行方式（项目根目录）：
    streamlit run web/app.py

页签：概览 / 业务构成 / 估值 / 投资备忘录 / 溯源
数据源：
    logs/output/consolidated.json   ——  `python -m agent.pipeline`
    logs/output/valuation.json      ——  `python -m computation.valuation`
    logs/output/memo.md             ——  `python -m computation.memo`
"""

import json
from pathlib import Path

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from agent.factory import build_research_agent
from agent.schemas import ResearchTask, RunEvent
from computation.pe_history import load_pe_history
from config import settings
from web.evidence import EvidenceError, EvidenceRef, EvidenceStore
from web.agent_run_view import AgentRunPresenter
from web.news_feed import NewsFeedError, load_news_feed
from web.period_comparison import load_period_snapshots
from web.research_graph import GraphContractError, load_research_graph
from web.research_snapshot import SnapshotError, load_research_snapshot
from web.shareholders import diff_snapshots, load_shareholder_series, pledge_exposure, snapshot_metrics
from web.subsidiary_profit import load_subsidiary_profit, subsidiary_treemap_nodes

ROOT = settings.BASE_DIR
OUT = settings.OUTPUT_DIR

# ---- 验证过的默认分类调色板（dataviz skill）----
CAT_LIGHT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
CAT_DARK = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"]
SURF_LIGHT, SURF_DARK = "#fcfcfb", "#1a1a19"
INK_LIGHT, INK_DARK = "#0b0b0b", "#ffffff"
GRID = "#e1e0d9"


# ---------------- 数据加载 ----------------


@st.cache_data(show_spinner=False)
def load_snapshot():
    return load_research_snapshot(OUT)


@st.cache_resource(show_spinner=False)
def load_graph():
    return load_research_graph(settings.DATA_DIR / "research_graph.v1.json")


@st.cache_resource(show_spinner=False)
def load_shareholders():
    return load_shareholder_series(settings.DATA_DIR / "shareholders.v1.json")


@st.cache_data(show_spinner=False)
def load_pe_view():
    return load_pe_history()


@st.cache_resource(show_spinner=False)
def load_subsidiaries():
    return load_subsidiary_profit()


@st.cache_resource(show_spinner=False)
def load_news():
    return load_news_feed()


@st.cache_data(show_spinner=False)
def load_interim_periods():
    artifact = settings.DATA_DIR / "interim_financials.v1.json"
    if artifact.exists():
        payload = json.loads(artifact.read_text(encoding="utf-8"))
        if payload.get("schema_version") == 1:
            return payload["snapshots"]
    return load_period_snapshots(sorted((settings.DATA_DIR / "02_interim_reports").glob("*.pdf")))


@st.cache_data(show_spinner=False)
def render_evidence_page(evidence_ref):
    return EvidenceStore(settings.DATA_DIR).render_pdf_page(evidence_ref)


@st.cache_data(show_spinner=False)
def load_trace(path_text):
    if not path_text:
        return []
    path = Path(path_text)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def fmt_money(v):
    if v is None:
        return "—"
    if abs(v) >= 1e8:
        return f"{v / 1e8:.2f} 亿"
    if abs(v) >= 1e4:
        return f"{v / 1e4:.1f} 万"
    return f"{v:,.0f}"


def fmt_pct(v):
    return "—" if v is None else f"{v:+.1f}%"


def build_color_map(reports, dark: bool):
    """按实体（分部名称）固定色槽，滑动年份时同一分部保持同色。"""
    palette = CAT_DARK if dark else CAT_LIGHT
    names = []
    for y in sorted(reports):
        for s in reports[y].get("segments", []):
            if s["type"] in ("product", "industry") and s["name"] not in names:
                names.append(s["name"])
    return {n: palette[i % len(palette)] for i, n in enumerate(names)}


# ---------------- 图表 ----------------


def donut_chart(segments, color_map, dark: bool, center_title: str):
    cats = [s["name"] for s in segments]
    vals = [s["revenue"] or 0 for s in segments]
    total = sum(vals) or 1
    if len(cats) > 8:
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        keep, drop = order[:8], order[8:]
        cats = [cats[i] for i in keep] + ["其他"]
        vals = [vals[i] for i in keep] + [sum(vals[i] for i in drop)]
    colors = [color_map.get(c, "#52514e") for c in cats]
    fig = go.Figure(
        go.Pie(
            labels=cats,
            values=vals,
            hole=0.58,
            sort=False,
            marker=dict(
                colors=colors, line=dict(color=(SURF_DARK if dark else SURF_LIGHT), width=2)
            ),
            textinfo="percent",
            textposition="inside",
            insidetextorientation="horizontal",
            hovertemplate="%{label}<br>%{value:,.0f} 元（%{percent}）<extra></extra>",
        )
    )
    fig.add_annotation(
        text=f"总营收<br>{fmt_money(total)}",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=15, color=INK_DARK if dark else INK_LIGHT),
    )
    fig.update_layout(
        margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor=SURF_DARK if dark else SURF_LIGHT,
        showlegend=True,
        legend=dict(orientation="h", y=-0.05, font=dict(color=INK_DARK if dark else INK_LIGHT)),
        height=420,
    )
    return fig


def trend_chart(reports, dark: bool):
    from plotly.subplots import make_subplots

    years = sorted(reports)
    rev = [reports[y]["headline_fields"].get("revenue", {}).get("value") or 0 for y in years]
    np_ = [
        reports[y]["headline_fields"].get("net_profit_attr", {}).get("value") or 0 for y in years
    ]
    c1 = CAT_LIGHT[0] if not dark else CAT_DARK[0]
    c2 = CAT_LIGHT[1] if not dark else CAT_DARK[1]
    bg = SURF_DARK if dark else SURF_LIGHT
    ink = INK_DARK if dark else INK_LIGHT
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=("营业收入", "归母净利"),
    )
    fig.add_bar(
        x=years,
        y=rev,
        name="营业收入",
        marker_color=c1,
        row=1,
        col=1,
        hovertemplate="%{x}年<br>营收 %{y:,.0f} 元<extra></extra>",
    )
    fig.add_bar(
        x=years,
        y=np_,
        name="归母净利",
        marker_color=c2,
        row=2,
        col=1,
        hovertemplate="%{x}年<br>归母净利 %{y:,.0f} 元<extra></extra>",
    )
    fig.update_layout(
        margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor=bg,
        font=dict(color=ink),
        showlegend=False,
        height=400,
    )
    fig.update_xaxes(gridcolor=GRID, showticklabels=True, row=2, col=1)
    fig.update_xaxes(gridcolor=GRID, showticklabels=False, row=1, col=1)
    fig.update_yaxes(gridcolor=GRID)
    return fig


def sensitivity_heatmap(val, dark: bool):
    s = val["sensitivity"]
    seq = [[0, "#cde2fb"], [0.5, "#6da7ec"], [1, "#256abf"]]  # 顺序蓝
    fig = go.Figure(
        go.Heatmap(
            z=s["matrix"],
            x=s["inp_labels"],
            y=s["ge_labels"],
            colorscale=seq,
            zmin=2.0,
            zmax=4.5,
            text=[[f"{v:.2f}" for v in row] for row in s["matrix"]],
            texttemplate="%{text} 亿",
            textfont=dict(color="#0b0b0b", size=13),
            xgap=3,
            ygap=3,
            hovertemplate="%{y} × %{x}<br>2026E 归母净利 %{z:.2f} 亿元<extra></extra>",
        )
    )
    fig.update_layout(
        margin=dict(l=10, r=10, t=34, b=10),
        paper_bgcolor=SURF_DARK if dark else SURF_LIGHT,
        font=dict(color=INK_DARK if dark else INK_LIGHT),
        title=dict(
            text="2026E 归母净利敏感性（亿元）",
            font=dict(size=14, color=INK_DARK if dark else INK_LIGHT),
        ),
        height=330,
        xaxis=dict(title="InP 放量情景", gridcolor=GRID),
        yaxis=dict(title="锗价情景", gridcolor=GRID),
    )
    return fig


def transmission_chart(view, dark: bool, focus_id: str | None = None):
    """Render an Obsidian-like star map while preserving financial semantics."""
    nodes = {node.id: node for node in view.nodes}
    colors = {"positive": "#16856b", "negative": "#c94f4f", "mixed": "#b07a1b"}
    labels = {"positive": "正向", "negative": "负向", "mixed": "双向"}
    center_id = focus_id if focus_id in nodes else ("yunnan_germanium" if "yunnan_germanium" in nodes else next(iter(nodes)))
    others = sorted((node_id for node_id in nodes if node_id != center_id), key=lambda item: (nodes[item].kind, nodes[item].label))
    import math
    positions = {center_id: (0.0, 0.0)}
    for index, node_id in enumerate(others):
        angle = 2 * math.pi * index / max(len(others), 1) + math.pi / 2
        positions[node_id] = (math.cos(angle), math.sin(angle))
    fig = go.Figure()
    for edge in view.edges:
        source, target = nodes[edge.source], nodes[edge.target]
        sx, sy = positions[source.id]
        tx, ty = positions[target.id]
        color = colors[edge.direction]
        fig.add_trace(
            go.Scatter(
                x=[sx, tx],
                y=[sy, ty],
                mode="lines",
                line=dict(color=color, width=3),
                hoverinfo="text",
                text=[
                    f"{edge.label}（{labels[edge.direction]}）<br>{edge.thesis}<br>监测：{edge.monitoring}"
                ] * 2,
                showlegend=False,
            )
        )
        fig.add_annotation(
            x=tx,
            y=ty,
            ax=sx,
            ay=sy,
            xref="x",
            yref="y",
            axref="x",
            ayref="y",
            showarrow=True,
            arrowhead=3,
            arrowsize=1.2,
            arrowwidth=2,
            arrowcolor=color,
        )
        fig.add_annotation(
            x=(sx + tx) / 2, y=(sy + ty) / 2, text=f"{edge.label} · {labels[edge.direction]}",
            showarrow=False, bgcolor="rgba(255,255,255,.88)" if not dark else "rgba(20,30,42,.88)",
            bordercolor=color, borderwidth=1, font=dict(size=10, color=INK_DARK if dark else INK_LIGHT),
        )
    kind_colors = {
        "policy": "#7356a8",
        "supply": "#2d6fa3",
        "demand": "#087f8c",
        "business": "#16856b",
        "company": "#102a43",
        "market": "#b07a1b",
        "valuation": "#c94f4f",
        "contract": "#826318",
        "input": "#4c78a8",
        "risk": "#c94f4f",
        "catalyst": "#e08b2c",
        "security": "#9c4f96",
    }
    fig.add_trace(
        go.Scatter(
            x=[positions[node.id][0] for node in view.nodes],
            y=[positions[node.id][1] for node in view.nodes],
            mode="markers+text",
            text=[node.label for node in view.nodes],
            textposition="bottom center",
            hovertext=[node.description or node.label for node in view.nodes],
            hovertemplate="%{text}<br>%{hovertext}<extra></extra>",
            marker=dict(
                size=[36 if node.id == center_id else 23 for node in view.nodes],
                color=[kind_colors.get(node.kind, "#667085") for node in view.nodes],
                line=dict(color="white", width=2),
            ),
            showlegend=False,
        )
    )
    fig.update_layout(
        height=520,
        margin=dict(l=20, r=20, t=20, b=30),
        paper_bgcolor=SURF_DARK if dark else SURF_LIGHT,
        plot_bgcolor=SURF_DARK if dark else SURF_LIGHT,
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        hoverlabel=dict(align="left"),
        annotations=list(fig.layout.annotations) + [dict(
            x=0.01, y=0.01, xref="paper", yref="paper", showarrow=False, align="left",
            text="绿=正向　红=负向　棕=双向｜点选聚焦后仅显示一跳关系",
            font=dict(size=11, color=INK_DARK if dark else INK_LIGHT),
        )],
    )
    return fig


# ---------------- 页面 ----------------

st.set_page_config(
    page_title="金融投研智能体 · 云南锗业 002428",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
<style>
  :root { --ink:#172033; --muted:#667085; --navy:#17324d; --teal:#0f766e; --coral:#d6604d; --line:#dbe5ea; --paper:#ffffff; --surface:#f5f9f9; }
  .stApp { background: var(--paper); color: var(--ink); }
  [data-testid="stHeader"] { background: transparent; }
  [data-testid="stSidebar"] { background:#f4f8f8; border-right:1px solid var(--line); }
  [data-testid="stSidebar"] * { color:var(--ink); }
  .block-container { max-width:1440px; padding-top:2rem; padding-bottom:4rem; }
  h1,h2,h3 { color:var(--navy); letter-spacing:-.02em; }
  div[data-testid="stMetric"] { background:white; border:1px solid var(--line); border-radius:12px; padding:16px 18px; box-shadow:0 2px 10px rgba(16,42,67,.04); }
  div[data-testid="stMetricLabel"] p { color:var(--muted) !important; }
  div[data-testid="stMetricValue"] { color:var(--navy) !important; }
  div[data-testid="stMetricDelta"] { font-weight:650; }
  .hero { background:linear-gradient(120deg,#effaf8 0%,#f8fbfd 72%,#fff5f2 140%); border:1px solid #d5e8e5; border-left:5px solid var(--teal); border-radius:16px; padding:28px 32px; margin-bottom:18px; box-shadow:0 8px 28px rgba(23,50,77,.06); }
  .hero .eyebrow { color:var(--teal); font-size:.78rem; font-weight:750; letter-spacing:.12em; text-transform:uppercase; }
  .hero h1 { color:var(--navy); margin:.3rem 0 .4rem; font-size:2rem; }
  .hero p { color:var(--muted); margin:0; max-width:850px; }
  .status { border:1px solid var(--line); background:white; padding:10px 14px; border-radius:10px; color:var(--muted); font-size:.88rem; }
  .thesis { border-left:4px solid var(--teal); background:white; padding:14px 18px; border-radius:0 10px 10px 0; margin:8px 0 18px; }
  .agent-shell { background:white; border:1px solid var(--line); border-radius:16px; padding:20px 22px; margin:8px 0 18px; box-shadow:0 4px 16px rgba(16,42,67,.05); }
  .agent-kicker { color:var(--teal); font-size:.76rem; font-weight:750; letter-spacing:.11em; text-transform:uppercase; }
  .agent-shell h3 { margin:.3rem 0 .35rem; }
  .agent-shell p { color:var(--muted); margin:0; }
  .agent-flow { display:grid; grid-template-columns:repeat(5,1fr); gap:8px; margin-top:16px; }
  .agent-step { background:var(--surface); border:1px solid #d8e8e6; border-radius:10px; padding:9px 10px; color:var(--navy); text-align:center; font-size:.82rem; font-weight:700; }
  .agent-guard { background:#eef7f7; border:1px solid #cce4e4; border-radius:12px; padding:14px 16px; margin-bottom:10px; }
  .agent-guard b { color:var(--navy); }
  .agent-guard p { margin:.3rem 0 0; color:var(--muted); font-size:.88rem; }
  @media (max-width:760px) { .agent-flow { grid-template-columns:1fr; } }
  button[data-baseweb="tab"] { font-weight:650; }
  button[data-baseweb="tab"][aria-selected="true"] { color:var(--teal); }
  div[data-baseweb="tab-highlight"] { background-color:var(--teal); }
</style>
""",
    unsafe_allow_html=True,
)

try:
    snapshot = load_snapshot()
except SnapshotError as exc:
    st.error(f"研究快照不可用：{exc}")
    st.code("python -m agent.pipeline", language="bash")
    st.stop()
reports, run_id = snapshot.reports, snapshot.run_id

# 侧栏
st.sidebar.markdown("## ◈ Research OS")
st.sidebar.caption("受控语料 · 可复现投研")
dark = False
st.sidebar.markdown("### 分析范围")
seg_key = st.sidebar.radio("业务口径", ["分产品", "分行业"], index=0)
seg_type = "product" if seg_key == "分产品" else "industry"
years = sorted(reports)
year = st.sidebar.slider("年份", min_value=years[0], max_value=years[-1], value=years[-1], step=1)
st.sidebar.divider()
st.sidebar.markdown("### 数据状态")
st.sidebar.caption(f"运行批次 `{run_id}`")
st.sidebar.caption(f"生成时间 {snapshot.generated_at}")
if snapshot.readiness.is_ready:
    st.sidebar.success("财务、估值、备忘录已就绪")
else:
    st.sidebar.warning("待生成：" + "、".join(snapshot.readiness.missing))

rep = reports[year]
hf = rep.get("headline_fields", {})
calc = rep.get("calc", {})

st.markdown(
    f"""
<section class="hero">
  <div class="eyebrow">BUY-SIDE RESEARCH WORKSPACE · 002428.SZ</div>
  <h1>云南锗业研究工作台</h1>
  <p>{year} 年报口径 · 财务、产业与估值证据在同一条可追溯链路中组织。所有判断区分事实、推论与观点。</p>
</section>
""",
    unsafe_allow_html=True,
)
st.markdown(
    f'<div class="status">数据批次 <b>{run_id}</b>　·　研究快照 {snapshot.generated_at}　·　当前口径 {year} 年</div>',
    unsafe_allow_html=True,
)

tab_agent, tab_ov, tab_seg, tab_model, tab_val, tab_holders, tab_news, tab_memo, tab_evidence, tab_src = st.tabs(
    ["智能体任务", "决策总览", "业务与产业链", "模型与预测", "自主估值", "股东与质押风险", "权威媒体", "投资备忘录", "结论证据", "运行证据"]
)


# ---- 智能体：任务 → 计划 → 工具 → 核验 → 运行清单 ----
with tab_agent:
    st.markdown(
        """
<section class="agent-shell">
  <div class="agent-kicker">CONTROLLED RESEARCH AGENT</div>
  <h3>金融投研智能体</h3>
  <p>从问题到结论的每一步都留下计划、工具、证据与核验记录。</p>
  <div class="agent-flow">
    <div class="agent-step">01 任务理解</div><div class="agent-step">02 生成计划</div>
    <div class="agent-step">03 调用工具</div><div class="agent-step">04 证据核验</div>
    <div class="agent-step">05 形成报告</div>
  </div>
</section>
""",
        unsafe_allow_html=True,
    )
    input_col, guard_col = st.columns([3, 2], gap="large")
    with input_col:
        st.markdown("#### 发起研究任务")
        task_text = st.text_area(
            "研究问题",
            value="分析云南锗业最新年度的盈利质量与估值风险，并给出可推翻结论的条件。",
            height=132,
            help="建议写明公司、期间、关注指标和期望输出。",
        )
        output_kind = st.selectbox(
            "交付物",
            ["analysis", "investment_memo", "fact_check"],
            format_func={
                "analysis": "研究分析",
                "investment_memo": "买方投资备忘录",
                "fact_check": "事实核查",
            }.get,
        )
        run_agent = st.button("开始研究", type="primary", width="stretch")
    with guard_col:
        st.markdown("#### 当前运行边界")
        mode_text = "DeepSeek · LLM 核心推理" if settings.has_llm() else "确定性离线演示"
        st.markdown(
            f'<div class="agent-guard"><b>推理模式</b><p>{mode_text}</p></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="agent-guard"><b>工具边界</b><p>按问题域开放财报、估值、股东、子公司与权威媒体工具；未知工具拒绝，高风险工具需批准。</p></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="agent-guard"><b>证据纪律</b><p>事实绑定来源；推论与观点必须包含反向验证条件。</p></div>',
            unsafe_allow_html=True,
        )

    if run_agent:
        if len(task_text.strip()) < 4:
            st.warning("请先输入至少 4 个字符的研究问题。")
        else:
            presenter = AgentRunPresenter()
            st.markdown("#### 实时工作流")
            live_progress = st.progress(0, text="准备运行")
            live_status = st.status("正在理解任务…", expanded=True)
            live_tools = st.empty()
            live_sources = st.empty()

            def render_event(event):
                """Render best-effort telemetry without controlling agent success."""
                try:
                    state = presenter.observe(event)
                    live_progress.progress(state.percent, text=state.label)
                    live_status.write(
                        f"{state.label} · `{event.stage}` · {event.status}"
                    )
                    if state.tools:
                        live_tools.dataframe(
                            pd.DataFrame(state.tools), width="stretch", hide_index=True
                        )
                    if state.sources:
                        live_sources.dataframe(
                            pd.DataFrame(state.sources), width="stretch", hide_index=True
                        )
                except Exception as exc:
                    st.session_state["agent_telemetry_warning"] = (
                        f"{type(exc).__name__}: {exc}"
                    )

            try:
                agent_result = build_research_agent().run(
                    ResearchTask(question=task_text.strip(), output_kind=output_kind),
                    on_event=render_event,
                )
                final_state = "complete" if agent_result.status == "completed" else "error"
                live_status.update(
                    label=(
                        "研究运行已完成"
                        if agent_result.status == "completed"
                        else "研究运行停止，请查看原因"
                    ),
                    state=final_state,
                    expanded=agent_result.status != "completed",
                )
                st.session_state["agent_result"] = agent_result.model_dump(mode="json")
            except Exception as exc:
                live_status.update(label="研究运行异常", state="error", expanded=True)
                st.error(f"智能体运行失败：{type(exc).__name__}: {exc}")

            if st.session_state.get("agent_telemetry_warning"):
                st.caption("实时进度展示已降级；研究结果与审计清单不受影响。")

    if "agent_result" in st.session_state:
        result = st.session_state["agent_result"]
        st.divider()
        st.markdown("### 本次研究运行")
        if result["status"] == "completed":
            st.success("研究任务已完成，全部结论通过证据契约。")
        elif result["status"] == "degraded":
            st.warning("研究已生成，但部分结论需要补证；下方列出具体问题。")
        else:
            st.error("研究任务未完成，请检查工具与模型调用记录。")
        if result.get("stop_reason") and result["stop_reason"] != "completed":
            stop_reason_labels = {
                "model_connection_error": "模型服务连接失败",
                "decision_error": "模型决策格式不符合契约",
                "tool_call_limit_reached": "达到工具调用上限",
                "turn_limit_reached": "达到最大决策轮数",
            }
            st.caption(
                "停止原因："
                + stop_reason_labels.get(
                    result["stop_reason"],
                    result["stop_reason"],
                )
            )
        issue_claim_ids = {
            issue.get("claim_id")
            for issue in result["verification"]["issues"]
            if issue.get("claim_id")
        }
        verified_claims = max(0, len(result["claims"]) - len(issue_claim_ids))
        status_cols = st.columns(4)
        status_cols[0].metric("运行状态", result["status"])
        status_cols[1].metric("执行模式", result["execution_mode"])
        status_cols[2].metric("工具步骤", len(result["tool_results"]))
        status_cols[3].metric(
            "结论核验",
            f"{verified_claims}/{len(result['claims'])}",
        )

        st.markdown("#### 工作流回放")
        replay = AgentRunPresenter()
        for event_data in result.get("events", []):
            replay.observe(RunEvent.model_validate(event_data))
        st.progress(replay.state.percent, text=replay.state.label)
        if replay.state.tools:
            st.caption("工具选择与执行结果")
            st.dataframe(
                pd.DataFrame(replay.state.tools), width="stretch", hide_index=True
            )
        if replay.state.sources:
            st.caption("本次调用的数据与证据定位")
            st.dataframe(
                pd.DataFrame(replay.state.sources), width="stretch", hide_index=True
            )

        plan_col, tool_col = st.columns([3, 2], gap="large")
        with plan_col:
            st.markdown("#### 执行计划")
            plan_steps = (result.get("plan") or {}).get("steps", [])
            st.dataframe(
                [
                    {
                        "步骤": step["id"],
                        "研究目的": step["purpose"],
                        "工具": step["tool"],
                        "依赖": ", ".join(step.get("depends_on", [])) or "—",
                    }
                    for step in plan_steps
                ],
                width="stretch",
                hide_index=True,
            )
            if not plan_steps:
                st.caption(
                    "本次运行在形成可执行计划前停止；请查看待补证问题和运行事件。"
                )
        with tool_col:
            st.markdown("#### 工具执行")
            st.dataframe(
                [
                    {
                        "工具": item["tool"],
                        "状态": item["status"],
                        "耗时(ms)": item["duration_ms"],
                        "证据": len(item.get("evidence", [])),
                    }
                    for item in result["tool_results"]
                ],
                width="stretch",
                hide_index=True,
            )

        if result["verification"]["issues"]:
            with st.expander(
                f"待补证问题 · {len(result['verification']['issues'])} 项", expanded=True
            ):
                for issue in result["verification"]["issues"]:
                    st.markdown(
                        f"- `{issue.get('claim_id') or 'run'}` · {issue['message']}"
                    )

        st.markdown("#### 已核验结论")
        claim_rows = [
            {
                "编号": claim["id"],
                "类型": {"fact": "事实", "inference": "推论", "opinion": "观点"}.get(
                    claim["kind"], claim["kind"]
                ),
                "结论": claim["text"],
                "证据数": len(claim.get("evidence_ids", [])),
                "反向验证": claim.get("falsifier") or "—",
            }
            for claim in result["claims"]
        ]
        st.dataframe(pd.DataFrame(claim_rows), width="stretch", hide_index=True, height=360)

        if result["claims"]:
            claim_lookup = {claim["id"]: claim for claim in result["claims"]}
            inspect_claim_id = st.selectbox(
                "查看单条结论证据",
                list(claim_lookup),
                format_func=lambda claim_id: f"{claim_id} · {claim_lookup[claim_id]['text'][:48]}",
                key="agent_claim_inspector",
            )
            inspected = claim_lookup[inspect_claim_id]
            with st.container(border=True):
                st.markdown(inspected["text"])
                st.caption(
                    "证据："
                    + (" · ".join(inspected.get("evidence_ids", [])) or "未绑定证据")
                )
                if inspected.get("falsifier"):
                    st.markdown(f"**反向验证条件：** {inspected['falsifier']}")

        with st.expander("工具证据与运行清单"):
            for tool_result in result["tool_results"]:
                st.markdown(
                    f"**{tool_result['tool']}** · {tool_result['status']} · "
                    f"{tool_result['duration_ms']} ms"
                )
                if tool_result.get("error"):
                    st.error(tool_result["error"])
                for evidence in tool_result.get("evidence", []):
                    st.caption(
                        f"{evidence['id']} · {evidence['source']} · {evidence['locator']}"
                    )
            st.code(result["manifest_path"], language=None)

        with st.expander("逐步决策与运行事件"):
            st.dataframe(
                [
                    {
                        "事件": item["kind"],
                        "阶段": item["stage"],
                        "状态": item["status"],
                        "说明": item.get("detail", {}).get(
                            "stop_reason",
                            item.get("detail", {}).get("message", "—"),
                        ),
                    }
                    for item in result.get("events", [])
                ],
                width="stretch",
                hide_index=True,
            )


# ---- 📊 概览：关键财务指标 + 营收趋势 ----
with tab_ov:
    st.subheader("决策总览")

    def _delta(key):
        return calc.get(key, {}).get("yoy_pct")

    cols = st.columns(4)
    metrics = [
        ("营业收入", hf.get("revenue"), _delta("revenue")),
        ("归母净利", hf.get("net_profit_attr"), _delta("net_profit_attr")),
        ("扣非净利", hf.get("net_profit_deducted"), _delta("net_profit_deducted")),
        ("经营现金流", hf.get("op_cash_flow"), _delta("op_cash_flow")),
    ]
    for col, (label, f, d) in zip(cols, metrics):
        val = f.get("value") if f else None
        col.metric(
            label,
            fmt_money(val),
            delta=None if d is None else f"{d:+.1f}%",
            delta_color=("normal" if (d is None or d >= 0) else "inverse"),
        )
    val = snapshot.valuation
    if val:
        st.markdown(
            f'<div class="thesis"><b>估值结论</b><br>{val.get("verdict", "暂无结论")}</div>',
            unsafe_allow_html=True,
        )
    chart_col, signal_col = st.columns([3, 2])
    with chart_col:
        st.markdown("#### 五年财务轨迹")
        st.plotly_chart(trend_chart(reports, dark), width="stretch")
    with signal_col:
        st.markdown("#### 研究信号")
        beat = calc.get("net_profit_attr", {}).get("beat", {})
        st.metric("市场预期检验", beat.get("verdict", "暂无一致预期"))
        st.markdown(
            "- **事实**：指标来自受控年报语料与确定性规则抽取。\n- **推论**：增长、敏感性与反推结果由纯计算模块生成。\n- **观点**：投资判断必须附带反向验证条件。"
        )
    st.divider()
    st.markdown("#### 同口径高频报告")
    st.caption("季度只与上年同季度比较，半年只与上年同期比较；不同累计期间不混比。")
    interim = load_interim_periods()
    period_labels = {item["label"]: item for item in interim}
    selected_period = st.selectbox("报告口径", list(period_labels), index=len(period_labels) - 1, key="interim_period")
    selected = period_labels[selected_period]
    metric_labels = {"revenue": "营业收入", "net_profit_attr": "归母净利", "net_profit_deducted": "扣非净利", "op_cash_flow": "经营现金流"}
    rows = []
    for key, label in metric_labels.items():
        item = selected["fields"].get(key, {})
        rows.append({
            "指标": label, "本期": fmt_money(item.get("value")), "上年同期": fmt_money(item.get("prev")),
            "同比": fmt_pct(item.get("yoy")), "来源": f"{Path(selected['source_path']).name} · P{selected['source_page']}",
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


# ---- 🥧 业务构成：环形图 + 明细表 ----
with tab_seg:
    st.subheader(f"业务结构 · {seg_key}")
    st.caption("同一业务在不同年份保持稳定配色；金额与占比均可回到年报来源页。")
    segs = [s for s in rep.get("segments", []) if s["type"] == seg_type]
    if not segs:
        st.warning(f"{year} 年未提取到{seg_key}数据")
    else:
        color_map = build_color_map(reports, dark)
        tbl = [
            {
                "分部": s["name"],
                "营收": fmt_money(s.get("revenue")),
                "占比": "—" if s.get("pct_2025") is None else f"{s['pct_2025']:.2f}%",
                "上年": fmt_money(s.get("revenue_prev")),
                "同比": fmt_pct(s.get("yoy_pct")),
                "来源页": f"P{s.get('source_page')}",
            }
            for s in segs
        ]
        st.dataframe(pd.DataFrame(tbl), width="stretch", hide_index=True)
        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(donut_chart(segs, color_map, dark, f"{year}"), width="stretch")
        with right:
            st.subheader("分部毛利率")
            gm = rep.get("gross_margins", [])
            if gm:
                gmt = [
                    {
                        "分部": g["name"],
                        "毛利率": (
                            f"{g['gross_margin_pct']:.2f}%"
                            if g.get("gross_margin_pct") is not None
                            else "—"
                        ),
                        "营收同比": fmt_pct(g.get("rev_yoy_pct")),
                    }
                    for g in gm
                    if g["type"] == seg_type
                ]
                st.dataframe(pd.DataFrame(gmt), width="stretch", hide_index=True)
            else:
                st.caption(f"{year} 年该口径毛利率数据缺失")

    st.divider()
    st.subheader("证据驱动的产业链传导")
    st.caption("每条边都是可证伪的投资推论，并绑定来源与监测指标；颜色同时配有文字方向标签。")
    try:
        graph = load_graph()
        node_options = {"全部链路": None, **{node.label: node.id for node in graph.nodes}}
        focus_labels = list(node_options)
        default_focus = focus_labels.index("云南锗业") if "云南锗业" in focus_labels else 0
        focus_label = st.selectbox("聚焦节点", focus_labels, index=default_focus, key="graph_focus")
        graph_view = graph.focus(node_options[focus_label])
        st.plotly_chart(transmission_chart(graph_view, dark, node_options[focus_label]), width="stretch")
        node_labels = {node.id: node.label for node in graph.nodes}
        direction_labels = {"positive": "正向", "negative": "负向", "mixed": "双向"}
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "传导": f"{node_labels[edge.source]} → {node_labels[edge.target]}",
                        "方向": direction_labels[edge.direction],
                        "投资含义（推论）": edge.thesis,
                        "监测指标": edge.monitoring,
                        "证据数": len(edge.evidence_ids),
                    }
                    for edge in graph_view.edges
                ]
            ),
            width="stretch",
            hide_index=True,
        )
    except GraphContractError as exc:
        st.error(f"产业链数据契约无效：{exc}")

    st.divider()
    st.subheader("子公司利润来源")
    subsidiary = load_subsidiaries()
    st.caption(
        f"{subsidiary.period} 年报披露口径 · 上市公司性质：{subsidiary.listed_company_nature}。"
        "颜色表示子公司自身净利润，不等同于归属于上市公司股东的净利润。"
    )
    treemap_nodes = subsidiary_treemap_nodes(subsidiary)
    treemap = go.Figure(
        go.Treemap(
            labels=[node.name for node in treemap_nodes],
            parents=[""] * len(treemap_nodes),
            values=[node.area_10000 for node in treemap_nodes],
            customdata=[
                [
                    node.net_profit_10000,
                    node.business,
                    node.nature,
                    "待补" if node.ownership_pct is None else f"{node.ownership_pct:.2f}%",
                ]
                for node in treemap_nodes
            ],
            marker=dict(
                colors=[node.net_profit_10000 for node in treemap_nodes],
                colorscale=[
                    [0, "#b42318"],
                    [0.48, "#f7d7d3"],
                    [0.5, "#edf1f5"],
                    [0.52, "#d7f0e4"],
                    [1, "#087f5b"],
                ],
                cmid=0,
                line=dict(color="white", width=3),
                colorbar=dict(title="净利润<br>（万元）", thickness=12),
            ),
            texttemplate=(
                "<b>%{label}</b><br>净利润 %{customdata[0]:+,.1f} 万"
                "<br><span style='font-size:11px'>%{customdata[1]}</span>"
            ),
            hovertemplate=(
                "<b>%{label}</b><br>主营：%{customdata[1]}<br>净利润：%{customdata[0]:+,.1f} 万"
                "<br>持股：%{customdata[3]}<br>性质：%{customdata[2]}"
                "<br>面积：净利润绝对额<extra></extra>"
            ),
            branchvalues="total",
            tiling=dict(packing="squarify", pad=3),
        )
    )
    treemap.update_layout(
        height=470,
        margin=dict(l=4, r=4, t=36, b=4),
        title=dict(
            text="主要子公司净利润分布 · 面积=利润绝对额，绿色=盈利，红色=亏损",
            x=0.01,
            font=dict(size=14),
        ),
        paper_bgcolor=SURF_DARK if dark else SURF_LIGHT,
    )
    st.plotly_chart(treemap, width="stretch")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "子公司": row.name,
                    "主营": row.business,
                    "持股": "待补" if row.ownership_pct is None else f"{row.ownership_pct:.2f}%",
                    "营收(万)": row.revenue_10000,
                    "净利润(万)": row.net_profit_10000,
                    "性质": row.nature,
                    "补贴(万)": "未按子公司披露" if row.subsidy_10000 is None else row.subsidy_10000,
                }
                for row in subsidiary.rows
            ]
        ),
        width="stretch",
        hide_index=True,
    )
    st.warning(
        "子公司净利润不可直接加总为归母净利润：内部交易抵销和少数股东损益尚未完成桥接；"
        "年报未按子公司披露的政府补助也不会被强行分摊。"
    )
    subsidiary_ref = EvidenceRef(
        "subsidiary_profit_2025",
        subsidiary.source_path,
        page=subsidiary.source_page,
        title="2025 年报主要子公司经营数据",
    )
    if st.button("核对子公司利润原页", key="subsidiary_source_page"):
        st.image(
            render_evidence_page(subsidiary_ref),
            caption=f"2025 年报第 {subsidiary.source_page} 页",
            width="stretch",
        )


# ---- 模型：三表、情景、校验与审计下载 ----
with tab_model:
    st.subheader("模型与预测")
    model_path = OUT / "model_package" / "model_output.json"
    workbook_path = OUT / "model_package" / "formula" / "banker_formula_workbook.xlsx"
    if not model_path.exists():
        st.info("模型包未生成：运行三表模型构建流程后再查看。")
    else:
        model = json.loads(model_path.read_text(encoding="utf-8"))
        manifest = model["manifest"]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("模型状态", manifest["status"])
        m2.metric("机械校验", f"{manifest['checks_passed']}/{manifest['check_count']}")
        m3.metric("预测区间", "2026E–2028E")
        m4.metric("开放假设", manifest["active_assumption_count"])
        st.warning("当前为筛选级模型：公式链和三表勾稽已验证，但预测驱动仍是集中假设，不构成公司指引或精确目标价。")
        scenario_label = st.radio("情景", ["base", "downside", "upside"], horizontal=True, key="model_scenario")
        scenario = model["scenarios"][scenario_label]
        rows = []
        for period, values in scenario.items():
            income, balance, cash_flow = values["income_statement"], values["balance_sheet"], values["cash_flow"]
            rows.append({
                "期间": period.replace("FY", "") + "E", "收入(亿元)": round(income["revenue"], 2),
                "毛利率": f"{income['gross_profit'] / income['revenue']:.1%}",
                "净利润(亿元)": round(income["net_income"], 2), "EPS": round(income["eps"], 3),
                "经营现金流(亿元)": round(cash_flow["cfo"], 2), "期末现金(亿元)": round(balance["cash"], 2),
                "债务(亿元)": round(balance["debt"], 2),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        with st.expander("校验与证据边界"):
            st.dataframe(pd.DataFrame(model["checks"]), width="stretch", hide_index=True)
            st.caption("历史事实由 Source Index 定位到年报页；预测单元格由 model_citations.json 定位到工作簿。")
        if workbook_path.exists():
            st.download_button(
                "下载可审计公式工作簿",
                workbook_path.read_bytes(),
                file_name="云南锗业_三表模型_screen-grade.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )


# ---- 💰 估值：敏感性热力图 + 估值面板 ----
with tab_val:
    st.subheader("财报事实驱动的自主估值")
    st.caption("相对估值与 DCF 均由确定性程序计算；券商预测仅在可用时作为外部对照。")
    val = snapshot.valuation
    if val is None:
        st.info("估值结果未生成：先在项目根目录运行 `python -m computation.valuation`")
    elif val.get("schema_version") != 2:
        st.warning("当前估值产物仍是旧契约，请运行 `python -m computation.valuation` 生成自主估值 v2。")
    else:
        mk, implied = val["market"], val["market_implied"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("现价", f"{mk['price']:.2f} 元", "2026-08-21")
        c2.metric("总市值", f"{mk['market_cap_100m']:.0f} 亿元")
        c3.metric("现价要求净利", f"{implied['required_net_profit_100m']:.2f} 亿元")
        c4.metric("现价要求 EPS", f"{implied['required_eps']:.2f} 元")
        st.info(val["verdict"])
        st.markdown("### FCFF DCF · 可复算现金流折现")
        dcf = snapshot.dcf
        if dcf is None:
            st.info("DCF 结果未生成：运行 `python -m computation.dcf` 后再查看。")
        else:
            dcf_wacc = dcf["wacc"]
            dcf_base = dcf["scenarios"]["base"]
            d1, d2, d3, d4 = st.columns(4)
            d1.metric("DCF 状态", dcf["status"])
            d2.metric("WACC", f"{dcf_wacc['value']:.2%}")
            d3.metric(
                "中性情景价值/股",
                f"{dcf_base['bridge']['value_per_share']:.2f} 元",
            )
            d4.metric("显式预测期", f"{len(dcf_base['schedule'])} 年")
            st.caption(
                "本模块只负责估值方法，不判断公司好坏，不提供买卖建议。"
                "负的程序化股权价值表示当前预测现金流与净债务桥无法支持正剩余价值，不能直接当作目标价。"
            )

            scenario_labels = {"downside": "悲观", "base": "中性", "upside": "乐观"}
            scenario_rows = []
            for name, scenario in dcf["scenarios"].items():
                terminal_share = scenario["terminal"]["terminal_value_pct_ev"]
                scenario_rows.append(
                    {
                        "情景": scenario_labels[name],
                        "永续增长": f"{scenario['terminal_growth']:.1%}",
                        "终值方法": scenario["terminal"]["method"],
                        "企业价值(亿)": round(
                            scenario["bridge"]["enterprise_value_100m"], 2
                        ),
                        "股权价值(亿)": round(
                            scenario["bridge"]["equity_value_100m"], 2
                        ),
                        "价值/股": round(scenario["bridge"]["value_per_share"], 2),
                        "终值占EV": (
                            "—" if terminal_share is None else f"{terminal_share:.1%}"
                        ),
                    }
                )
            st.dataframe(pd.DataFrame(scenario_rows), width="stretch", hide_index=True)

            with st.expander("事实基础与假设一致性核验"):
                history_rows = dcf["historical_basis"]["rows"]
                st.markdown("**事实基础**")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "期间": item["period"],
                                "收入(亿)": round(item["revenue"], 2),
                                "毛利率": f"{item['gross_margin']:.1%}",
                                "资本开支/收入": f"{item['capex_pct_revenue']:.1%}",
                                "NWC/收入": f"{item['nwc_pct_revenue']:.1%}",
                                "应收天数": round(item["ar_days"], 1),
                                "存货天数": round(item["inventory_days"], 1),
                                "应付天数": round(item["ap_days"], 1),
                                "来源": " · ".join(item["source_ids"]),
                            }
                            for item in history_rows
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )
                st.markdown("**核心假设与历史区间核验**")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "情景": scenario_labels[item["scenario"]],
                                "假设项": item["assumption"],
                                "是否一致": "是" if item["consistent"] else "需解释",
                                "不确定性": (
                                    "高" if item["high_uncertainty"] else "一般"
                                ),
                                "说明": item["explanation"],
                            }
                            for item in dcf["assumption_checks"]
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )

            with st.expander("WACC 构成与来源"):
                wacc_names = {
                    "risk_free_rate": "无风险利率",
                    "equity_risk_premium": "股权风险溢价",
                    "beta": "Beta",
                    "pretax_cost_of_debt": "税前债务成本",
                    "tax_rate": "税率",
                }
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "输入": wacc_names[name],
                                "取值": f"{item['value']:.2%}" if name != "beta" else f"{item['value']:.3f}",
                                "分类": item["classification"],
                                "置信度": item["confidence"],
                                "截至": item["as_of"],
                                "来源": item["source_label"],
                            }
                            for name, item in dcf_wacc["inputs"].items()
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )
                st.code(dcf_wacc["formula"], language=None)
                st.caption(
                    f"权益权重 {dcf_wacc['equity_weight']:.2%} · "
                    f"债务权重 {dcf_wacc['debt_weight']:.2%} · "
                    f"股权成本 {dcf_wacc['cost_of_equity']:.2%} · "
                    f"税后债务成本 {dcf_wacc['after_tax_cost_of_debt']:.2%}"
                )

            with st.expander("逐年 FCFF 与折现过程"):
                dcf_scenario_name = st.radio(
                    "DCF 情景",
                    ["base", "downside", "upside"],
                    format_func=lambda name: scenario_labels[name],
                    horizontal=True,
                    key="dcf_scenario",
                )
                selected_dcf = dcf["scenarios"][dcf_scenario_name]
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "期间": item["period"],
                                "EBIT": round(item["ebit"], 3),
                                "现金税": round(item["cash_taxes"], 3),
                                "NOPAT": round(item["nopat"], 3),
                                "折旧": round(item["depreciation"], 3),
                                "资本开支": round(item["capex"], 3),
                                "营运资本变化": round(item["change_nwc"], 3),
                                "FCFF": round(item["fcff"], 3),
                                "折现因子": round(item["discount_factor"], 4),
                                "FCFF现值": round(item["pv_fcff"], 3),
                            }
                            for item in selected_dcf["schedule"]
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )
                st.code("FCFF = EBIT×(1-税率) + 折旧摊销 - 资本开支 - 营运资本变化", language=None)
                if selected_dcf["terminal"]["warning"]:
                    st.warning(selected_dcf["terminal"]["warning"])

            st.markdown("#### WACC × 永续增长率敏感性")
            sensitivity = dcf["sensitivity"]
            matrix = sensitivity["value_per_share_matrix"]
            wacc_labels = [f"{value:.2%}" for value in sensitivity["wacc_values"]]
            growth_labels = [
                f"{value:.2%}" for value in sensitivity["terminal_growth_values"]
            ]
            sensitivity_chart = go.Figure(
                go.Heatmap(
                    z=matrix,
                    x=growth_labels,
                    y=wacc_labels,
                    colorscale="RdYlGn",
                    text=[
                        ["—" if value is None else f"{value:.2f}" for value in row]
                        for row in matrix
                    ],
                    texttemplate="%{text}",
                    hovertemplate="WACC %{y}<br>g %{x}<br>价值/股 %{text} 元<extra></extra>",
                    colorbar=dict(title="元/股"),
                )
            )
            sensitivity_chart.add_shape(
                type="rect",
                x0=1.5,
                x1=2.5,
                y0=1.5,
                y1=2.5,
                line=dict(color="#17233b", width=3),
            )
            sensitivity_chart.update_layout(
                height=420,
                xaxis_title="永续增长率",
                yaxis_title="WACC",
                margin=dict(l=20, r=20, t=20, b=20),
                paper_bgcolor=SURF_DARK if dark else SURF_LIGHT,
            )
            st.plotly_chart(sensitivity_chart, width="stretch")

            with st.expander("观点、局限性与来源账本"):
                st.markdown(f"**分类说明：** {dcf['classification_note']}")
                for warning in dcf["qa"]["warnings"]:
                    st.markdown(f"- {warning}")
                if dcf["qa"]["hard_failures"]:
                    st.error("硬失败：" + "、".join(dcf["qa"]["hard_failures"]))
                st.dataframe(
                    pd.DataFrame(dcf["source_ledger"]),
                    width="stretch",
                    hide_index=True,
                )
        st.markdown("#### PE(TTM) 与历史位置")
        try:
            pe_view = load_pe_view()
            p1, p2, p3, p4 = st.columns(4)
            p1.metric("当前 PE(TTM)", f"{pe_view['current_pe_ttm']:.2f}x")
            p2.metric("现有样本分位", f"{pe_view['available_period']['percentile']:.1f}%")
            p3.metric("样本中位数", f"{pe_view['available_period']['median']:.2f}x")
            p4.metric("有效样本", f"{pe_view['valid_sample_count']} 日")
            pe_frame = pd.DataFrame(pe_view["series"])
            st.line_chart(pe_frame.set_index("date")["pe_ttm"], height=240)
            window_text = []
            for label, window in pe_view["windows"].items():
                value = f"{window['percentile']:.1f}%" if window["available"] else "数据不足"
                window_text.append(f"{label.upper()}：{value}")
            st.caption(
                f"覆盖 {pe_view['coverage_start']} 至 {pe_view['as_of']} · "
                + " · ".join(window_text)
                + f" · 排除非正/无效样本 {pe_view['excluded_sample_count']} 个"
            )
            if not all(window["available"] for window in pe_view["windows"].values()):
                st.warning("目前真实行情覆盖不足 3 年；短样本分位已展示，3年/5年分位保持禁用，后续扩充历史数据后自动开放。")
            with st.expander("PE 口径与限制"):
                for limitation in pe_view["limitations"]:
                    st.markdown(f"- {limitation}")
        except (OSError, ValueError) as exc:
            st.warning(f"PE 历史视图暂不可用：{exc}")
        st.markdown("#### 五年财报事实与派生指标")
        st.dataframe(pd.DataFrame([{
            "期间": item["year"], "收入(亿)": item["revenue_100m"],
            "毛利率": f"{item['gross_margin_pct']:.2f}%", "归母净利(亿)": item["net_profit_100m"],
            "计算EPS": item["calculated_eps"], "披露EPS": item["reported_eps"],
            "每股净资产": item["book_value_per_share"], "净利率": f"{item['net_margin_pct']:.2f}%",
            "ROE": f"{item['roe_pct_calculated']:.2f}%", "财务来源": "年报P7",
        } for item in val["history"]]), width="stretch", hide_index=True)
        st.caption("历史每股指标暂以当前总股本复算，并与年报披露 EPS 对照；该口径不会隐藏股本近似。")
        st.markdown("#### 独立三情景")
        scenario_names = {"conservative": "保守", "base": "基准", "optimistic": "乐观"}
        st.dataframe(pd.DataFrame([{
            "情景": scenario_names[name], "自主收入(亿)": row["revenue_100m"],
            "净利率": f"{row['net_margin_pct']:.2f}%", "自主净利(亿)": row["net_profit_100m"],
            "EPS": row["eps"], "PE": row["pe_multiple"], "PB": row["pb_multiple"],
            "PE价值/股": row["pe_value_per_share"], "PB价值/股": row["pb_value_per_share"],
            "质量加权价值/股": row["blended_value_per_share"],
        } for name, row in val["scenarios"].items()]), width="stretch", hide_index=True)
        st.warning(val["independent_assumptions"]["evidence_limit"])
        with st.expander("假设表（事实 / 假设 + 来源）"):
            for a in val["assumptions"]:
                st.markdown(f"- **[{a['label']}]** {a['assumption']}　——　{a['source']}")
        with st.expander("可选券商对照（不进入自主估值）"):
            broker = val["broker_comparison"]
            if broker["status"] == "available":
                st.dataframe(pd.DataFrame(broker["rows"]), width="stretch", hide_index=True)
            else:
                st.caption("未提供券商数据；自主估值不受影响。")
        latest_ref = EvidenceRef("valuation_latest", val["history"][-1]["report_path"], page=7, title="2025 年报主要财务数据")
        if st.button("核对 2025 年报财务原页", key="valuation_source_page"):
            st.image(render_evidence_page(latest_ref), caption="2025 年报第 7 页", width="stretch")
        with st.expander("风险提示"):
            for risk in val["risks"]:
                st.markdown(f"- {risk}")


# ---- 👥 股东与质押风险 ----
with tab_holders:
    st.subheader("股东结构与质押压力")
    st.caption("区分自然人控制、可验证国有持股下限、北向名义持有人、机构退出未知语义和质押压力暴露。")
    series = load_shareholders()
    options = {item.period: item for item in series}
    selected_period = st.selectbox("报告期", list(options), index=len(options) - 1, key="holder_period")
    current = options[selected_period]
    metrics = snapshot_metrics(current)
    pledge = pledge_exposure(current)
    h1, h2, h3, h4 = st.columns(4)
    h1.metric("自然人控制链", "20.01%", "非国资控制")
    h2.metric("可验证国有持股下限", f"{metrics['state_owned_verified_lower_bound_pct']:.2f}%")
    h3.metric("北向代理持股", f"{metrics['northbound_proxy_pct']:.2f}%", f"{metrics['northbound_proxy_shares']:,} 股")
    h4.metric("控股股东质押率", f"{pledge['controlling_holder_pledged_pct']:.1f}%", f"压力：{pledge['risk_level']}")
    st.info(metrics["northbound_note"])
    st.warning(pledge["explanation"])
    st.dataframe(pd.DataFrame([{
        "股东": item.name, "持股": item.shares, "比例": f"{item.pct:.2f}%",
        "分类": item.category, "分类依据": item.basis, "质押股数": item.pledged_shares,
    } for item in current.holders]), width="stretch", hide_index=True)
    current_index = series.index(current)
    if current_index:
        st.markdown(f"#### 较 {series[current_index - 1].period} 的前十大变化")
        status_labels = {"new_to_top_ten": "新进入前十", "out_of_top_ten_unknown": "跌出前十（后续持仓未知）", "increased": "增持", "decreased": "减持", "unchanged": "不变"}
        st.dataframe(pd.DataFrame([{
            "股东": item.name, "状态": status_labels[item.status], "期初股数": item.starting_shares,
            "期末股数": item.ending_shares, "变动股数": item.share_change, "比例变化(百分点)": item.pct_point_change,
        } for item in diff_snapshots(series[current_index - 1], current)]), width="stretch", hide_index=True)
    source_ref = EvidenceRef(f"holders_{current.period}", current.source_path, page=current.source_pages[0], title=f"{current.period} 股东披露")
    if st.button("查看股东披露原页", key=f"holder_source_{current.period}"):
        st.image(render_evidence_page(source_ref), caption=f"{current.period} · 原始第 {current.source_pages[0]} 页", width="stretch")


# ---- 权威媒体：白名单、短摘要、原文链接 ----
with tab_news:
    st.subheader("权威媒体与公司事件")
    st.caption("仅收录白名单权威源的元数据与必要短摘要；事实报道、公告转载和观点分层展示。")
    try:
        feed = load_news()
        topic_options = sorted({topic for item in feed.items for topic in item.topics})
        selected_topics = st.multiselect("主题筛选", topic_options, default=[], key="news_topics")
        visible = [
            item
            for item in feed.items
            if not selected_topics or set(selected_topics).intersection(item.topics)
        ]
        for item in visible:
            date_text = item.published_at[:10]
            st.markdown(f"#### [{item.title}]({item.url})")
            st.caption(f"{item.source} · {date_text} · {item.classification} · {' / '.join(item.topics)}")
            st.write(item.summary)
            st.divider()
        if not visible:
            st.info("当前筛选条件下没有新闻。")
        st.info("新闻是研究线索，不替代公司公告和财报原文；正文版权归原媒体，系统不保存全文。")
    except (OSError, NewsFeedError) as exc:
        st.warning(f"新闻源暂不可用：{exc}")


# ---- 📄 投资备忘录 ----
with tab_memo:
    st.subheader("买方投资备忘录（选题6）")
    memo_md = snapshot.memo_markdown
    if memo_md is None:
        st.info("备忘录未生成：先在项目根目录运行 `python -m computation.memo`")
    else:
        st.markdown(memo_md)


# ---- 🔗 结论到原始证据 ----
with tab_evidence:
    st.subheader("结论证据工作区")
    st.caption("选择一条投资推论，逐项核对原始 PDF 页或 Markdown 章节；无法精确定位时明确降级。")
    try:
        graph = load_graph()
        claims = graph.claims()
        edges = {edge.id: edge for edge in graph.edges}
        claim_labels = {f"{edges[claim.id].label}｜{claim.text}": claim for claim in claims}
        selected_label = st.selectbox("研究结论", list(claim_labels), key="evidence_claim")
        claim = claim_labels[selected_label]
        direction_labels = {"positive": "正向", "negative": "负向", "mixed": "双向"}
        st.info(
            f"类型：推论　｜　传导方向：{direction_labels.get(claim.direction, '未标注')}\n\n"
            f"{claim.text}\n\n监测指标：{claim.monitoring}"
        )
        store = EvidenceStore(settings.DATA_DIR)
        for evidence_id in claim.evidence_ids:
            ref = graph.evidence[evidence_id]
            try:
                resolved = store.resolve(ref)
            except EvidenceError as exc:
                st.error(f"证据 {evidence_id} 无法读取：{exc}")
                continue
            with st.container(border=True):
                st.markdown(f"**{ref.title or ref.path}**")
                st.caption(
                    f"{resolved.location_label} · {ref.reliability} · 受控语料 `{ref.path}`"
                )
                if resolved.precision == "page":
                    if st.button(
                        f"查看原始第 {ref.page} 页",
                        key=f"evidence_page_{claim.id}_{evidence_id}",
                    ):
                        try:
                            st.image(
                                render_evidence_page(ref),
                                caption=f"{ref.title or ref.path} · 原始第 {ref.page} 页",
                                width="stretch",
                            )
                        except EvidenceError as exc:
                            st.error(f"原页渲染失败：{exc}")
                elif resolved.precision == "section":
                    with st.expander("查看精确章节"):
                        st.markdown(resolved.excerpt)
                else:
                    st.warning("当前证据只能定位到文件级；系统不会生成或展示伪摘录。")
    except GraphContractError as exc:
        st.error(f"结论证据契约无效：{exc}")


# ---- 🔍 溯源 ----
with tab_src:
    st.subheader("运行证据")
    st.caption("这里展示真实执行事件，不以说明文字代替溯源证据。")
    events = load_trace(str(snapshot.trace_path) if snapshot.trace_path else None)
    e1, e2, e3 = st.columns(3)
    e1.metric("留痕事件", len(events))
    e2.metric("访问文件", len({e.get("path") for e in events if e.get("type") == "file_access"}))
    e3.metric("计算记录", sum(e.get("type") == "computation" for e in events))
    if events:
        event_types = sorted({e.get("type", "unknown") for e in events})
        selected = st.multiselect("事件类型", event_types, default=event_types)
        rows = [
            {
                "时间": e.get("t"),
                "类型": e.get("type"),
                "对象": e.get("tool") or e.get("field") or e.get("path") or e.get("stage"),
                "结果": e.get("result") or e.get("msg") or e.get("year"),
            }
            for e in events
            if e.get("type") in selected
        ]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.warning("当前批次的留痕文件不可用。请重新运行核心 pipeline 生成新的执行证据。")
    with st.expander("运行说明（依赖）"):
        st.code(
            ".\\dev.ps1 setup\n"
            ".\\dev.ps1 check\n"
            ".\\dev.ps1 quality\n"
            ".\\dev.ps1 pipeline   # 需要配置真实 LLM 密钥时才访问外部服务\n"
            ".\\dev.ps1 web",
            language="powershell",
        )
