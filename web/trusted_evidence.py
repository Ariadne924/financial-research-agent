"""Trusted-evidence workspace for inspecting the retrieval-to-evidence seam."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from agent.schemas import EvidenceBundle
from tools.corpus_retrieval import CorpusIndex
from tools.evidence_compiler import EvidenceCompiler, EvidenceRequest

ROUTE_LABELS = {
    "original": "原始问题",
    "metric_ontology": "指标本体",
    "document_structure": "文档结构",
    "semantic_candidate": "语义候选",
}


def compile_workspace_bundle(data_dir: Path, question: str) -> EvidenceBundle:
    """Compile evidence from the current versioned corpus index."""

    root = Path(data_dir)
    index_path = root / "corpus_index.v2.json"
    if not index_path.is_file():
        index_path = root / "corpus_index.v1.json"
    if not index_path.is_file():
        raise FileNotFoundError("缺少受控语料索引；请先运行 .\\dev.ps1 corpus-index。")
    index = CorpusIndex.load(index_path, root)
    return EvidenceCompiler(index).compile(EvidenceRequest(question=question))


def evidence_rows(bundle: EvidenceBundle) -> list[dict[str, object]]:
    """Return presentation rows without dropping provenance fields."""

    return [
        {
            "排序": item.rank,
            "证据编号": item.evidence.id,
            "来源定位": f"{item.evidence.source} · {item.evidence.locator}",
            "检索路线": "、".join(
                ROUTE_LABELS.get(route, route) for route in item.retrieval_routes
            ),
            "重排分数": item.rerank_score,
            "原文证据": item.evidence.excerpt or "",
        }
        for item in bundle.items
    ]


def render_trusted_evidence_workspace(data_dir: Path) -> None:
    """Render a question-specific evidence bundle with explicit gaps."""

    st.subheader("可信证据编译", icon=":material/fact_check:")
    st.caption(
        "同一个问题经原始表述、指标本体和文档结构多路检索后，"
        "只保留可回到原文件的连续原文片段；这里展示的是候选证据，不自动等同于结论。"
    )
    with st.form("trusted_evidence_form", border=True):
        question = st.text_input(
            "证据检索问题",
            value="云南锗业2025年的经营现金流是多少？",
            key="trusted_evidence_question",
        )
        submitted = st.form_submit_button("重新编译证据", icon=":material/search:")

    if not question.strip():
        st.info("输入研究问题后才能编译证据。", icon=":material/info:")
        return
    try:
        state_key = "trusted_evidence_bundle"
        cached = st.session_state.get(state_key)
        cached_question = cached.get("question") if isinstance(cached, dict) else None
        if submitted or cached_question != question.strip():
            bundle = compile_workspace_bundle(data_dir, question.strip())
            st.session_state[state_key] = bundle.model_dump(mode="json")
        else:
            bundle = EvidenceBundle.model_validate(cached)
    except (FileNotFoundError, OSError, ValueError) as exc:
        st.warning(str(exc), icon=":material/warning:")
        return

    status_label = {
        "complete": "证据包完整",
        "partial": "部分完成",
        "no_answer": "证据不足",
    }[bundle.status]
    status_color = {"complete": "green", "partial": "orange", "no_answer": "red"}[bundle.status]
    with st.container(horizontal=True, wrap=True, gap="small"):
        st.badge(status_label, color=status_color)
        st.badge(f"{len(bundle.items)} 条原文证据", color="blue")
        st.badge(f"{len(bundle.query_plan.routes)} 路检索", color="gray")
        if bundle.query_plan.metric_id:
            st.badge(bundle.query_plan.metric_id, color="violet")

    plan = bundle.query_plan
    period = " / ".join(
        str(value)
        for value in (plan.period_year, plan.period_type, plan.period_basis)
        if value not in (None, "unknown")
    )
    st.table(
        {
            "证据包": bundle.bundle_id,
            "指标解析": plan.metric_id or f"{plan.metric_status}（不自动合并）",
            "期间口径": period or "问题未限定",
            "报表范围": plan.consolidation_scope,
        },
        border="horizontal",
        width="content",
    )
    if bundle.gap_reason:
        st.warning(bundle.gap_reason, icon=":material/report:")

    rows = evidence_rows(bundle)
    if not rows:
        st.error("没有证据进入推理上下文，系统应拒绝生成事实性答案。")
        return
    for row, item in zip(rows, bundle.items, strict=True):
        with st.container(border=True):
            with st.container(horizontal=True, wrap=True, vertical_alignment="center"):
                st.markdown(f"**{row['排序']}. `{row['证据编号']}`**")
                st.badge(f"重排 {row['重排分数']:.3f}", color="gray")
            st.caption(f"{row['来源定位']} · {row['检索路线']}")
            st.markdown(f"> {row['原文证据']}")
            with st.expander("查看完整性指纹", icon=":material/fingerprint:"):
                st.code(
                    "引用片段 SHA-256  "
                    f"{item.evidence.content_sha256}\n来源 chunk SHA-256  "
                    f"{item.source_content_sha256}\n原文档 SHA-256  "
                    f"{item.evidence.sha256}",
                    language="text",
                )


__all__ = [
    "compile_workspace_bundle",
    "evidence_rows",
    "render_trusted_evidence_workspace",
]
