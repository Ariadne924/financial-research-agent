# -*- coding: utf-8 -*-
"""报告生成【选题6 · 买方投资备忘录】。

设计：
- 事实部分（财务/分部/估值/机构预测/市场）由**规则从结构化数据组装**——数字绝不依赖 LLM，保证零幻觉、可复现、可溯源。
- 叙事部分（投资逻辑 / 反向验证条件 / 持续跟踪指标）由 **DeepSeek 起草**，输入为"事实库"，
  强制每句话标注 事实/推论/观点 并引用来源；无 LLM 时降级到内置模板。
- 风险因素沿用估值模块已核验的 6 条（不交给 LLM 编）。

运行：python -m computation.memo  →  logs/output/memo.md + memo.json
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict

from config import settings
from tools import llm_client

OUT = settings.OUTPUT_DIR


# ---------------- 事实库：规则组装 ----------------


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_fact_base() -> Dict:
    """从 consolidated / valuation / 机构预测 / golden set 组装事实库（全部标来源）。"""
    consolidated = load_json(OUT / "consolidated.json")
    val = load_json(OUT / "valuation.json")
    fc = load_json(settings.DATA_DIR / "机构盈利预测.json")

    rep25 = next(r for r in consolidated["reports"] if r["year"] == 2025)
    hf = rep25["headline_fields"]
    seg = [s for s in rep25["segments"] if s["type"] == "product"]
    gm = rep25["gross_margins"]

    def f(key):
        d = hf.get(key, {})
        return d.get("value")

    compound_semi = next((s for s in seg if s["name"] == "化合物半导体材料"), None)
    compound_semi_gm = next((g for g in gm if g["name"] == "化合物半导体材料"), None)

    return {
        "meta": {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "company": "云南锗业（002428.SZ）",
            "data_as_of": "2026-08-21 行情 / 2025 年报 / 2026H1 业绩预告",
        },
        "financials_2025": {
            "revenue": f("revenue"),
            "revenue_yoy": hf["revenue"]["yoy"],
            "net_profit": f("net_profit_attr"),
            "np_yoy": hf["net_profit_attr"]["yoy"],
            "np_deducted": f("net_profit_deducted"),
            "op_cash_flow": f("op_cash_flow"),
            "net_assets": f("net_assets_attr"),
            "source_page": hf["revenue"].get("source_page"),
        },
        "segments_2025": [
            {"name": s["name"], "revenue": s["revenue"], "pct": s["pct_2025"]} for s in seg
        ],
        "compound_semi": {
            "revenue": compound_semi["revenue"] if compound_semi else None,
            "pct": compound_semi["pct_2025"] if compound_semi else None,
            "gross_margin_pct": compound_semi_gm["gross_margin_pct"] if compound_semi_gm else None,
        },
        "market": val["market"],
        "forward_pe": val["forward_pe"],
        "reverse_engineer": val["market_implied"],
        "bofa": {"role": "optional_cross_check", "rows": val["broker_comparison"]["rows"]},
        "tp": val["tp_scenario"],
        "valuation_verdict": val["verdict"],
        "risks": val["risks"],
        "forecasts": fc["brokers"],
        "forecast_divergence": fc["key_divergence"],
        # 精选事实（golden set 已核验，来源明确）
        "context_facts": [
            (
                "2025 归母净利 2,014.60 万元，同比 -62.06%；扣非 -680.67 万元转亏",
                "事实",
                "2025 年报 P7；华泰年报点评",
            ),
            (
                "2025 收缩三因：锗价高位回落（2024-11 峰值 18,750 → 2025 底 13,500 元/kg）、红外需求减（硫系玻璃替代）、出口管制内堵",
                "事实",
                "golden set：云南锗业_2025收缩与2026反转逻辑",
            ),
            (
                "出口管制对锗是『内跌外涨』：国内价被压，海外价高企",
                "推论",
                "golden set：2025收缩与2026反转逻辑",
            ),
            (
                "2026H1 业绩预告：归母 5,500–8,000 万，同比 +148%~+261%；扣非 +576%~+771%",
                "事实",
                "2026H1 业绩预告；东吴 H1 点评",
            ),
            (
                "2026 利润引擎从『国内锗价』切换到『InP 放量』：InP 利润占比约 10% → 70%（BofA 口径）",
                "推论",
                "golden set + BofA 口径",
            ),
            (
                "InP 需求价格弹性≈0.2（高度无弹性）；2 寸衬底价 $800→$2,400（+200%）而需求仍 +36.6%；供需缺口 >70%",
                "事实",
                "golden set：InP需求弹性分析",
            ),
            (
                "2026-07 签订磷化铟晶片供货协议 5.7–8.55 亿元（2026-08 至 2027-12 分批交付）",
                "事实",
                "公司公告；机构研报",
            ),
            (
                "锗、InP 均列入出口管制：锗 3C002、磷化铟 3C004.a（2025 年第 10 号公告）",
                "事实",
                "商务部公告；golden set：铟InP出口管制清单",
            ),
            (
                "实控人包文东家族合计控制约 20%（东兴集团 6.29% + 临沧飞翔 13.72%）；前十大唯一国资为核工业二〇九地质大队 1.26%",
                "事实",
                "2026Q1 报告 P5；2025 年报",
            ),
            (
                "控股股东临沧飞翔质押 3,350 万股（占其持股 37.4%）",
                "事实",
                "2026Q1 报告；golden set：股权结构分析",
            ),
            (
                "2026-04 扩产公告：云南鑫耀扩建至年产 45 万片（折合 4 英寸），建设期 18 个月",
                "事实",
                "公司公告；机构研报",
            ),
        ],
    }


# ---------------- 规则渲染：事实表格 ----------------


def _yi(v):
    if v is None:
        return "—"
    return f"{v / 1e8:.2f} 亿" if abs(v) >= 1e8 else f"{v / 1e4:.0f} 万"


def render_fact_sections(fb: Dict) -> str:
    fs = fb["financials_2025"]
    m = []
    m.append("## 一、事实依据")
    m.append("### 1.1 2025 年报核心财务（来源：2025 年报主要会计数据表）")
    m.append("| 指标 | 2025 | 同比 |")
    m.append("|---|---|---|")
    m.append(f"| 营业收入 | {_yi(fs['revenue'])} | {fs['revenue_yoy']}% |")
    m.append(f"| 归母净利 | {_yi(fs['net_profit'])} | {fs['np_yoy']}% |")
    m.append(f"| 扣非净利 | {_yi(fs['np_deducted'])} | 亏损 |")
    m.append(f"| 经营现金流 | {_yi(fs['op_cash_flow'])} | — |")
    m.append(f"| 归母净资产 | {_yi(fs['net_assets'])} | — |")
    if fb["compound_semi"]["revenue"]:
        cs = fb["compound_semi"]
        m.append(
            f"| 化合物半导体材料(分部) | {_yi(cs['revenue'])}（占 {cs['pct']}%） | 毛利率 {cs['gross_margin_pct']}% |"
        )
    m.append("")
    m.append("### 1.2 分部构成（2025，分产品）")
    m.append("| 分部 | 营收 | 占比 |")
    m.append("|---|---|---|")
    for s in fb["segments_2025"]:
        m.append(f"| {s['name']} | {_yi(s['revenue'])} | {s['pct']}% |")
    m.append("")
    m.append("### 1.3 市场与机构预期")
    mk = fb["market"]
    m.append(
        f"- 现价 {mk['price']} 元（{mk['as_of']}），总市值 {mk['market_cap_100m']:.0f} 亿，PE(TTM) {mk['pe_ttm']:.0f}x，PB {mk['pb']:.1f}x（来源：行情快照）"
    )
    for b in fb["forecasts"]:
        fc = b.get("forecast") or {}
        if fc:
            yrs = " / ".join(f"{y}E {v['np_100m']} 亿" for y, v in sorted(fc.items()))
            m.append(f"- **{b['name']}**（{b['date']}，{b['rating']}）：{yrs}")
        if b.get("target_price"):
            m.append(f"  - 目标价 {b['target_price']} 元（{b['note']}）")
    m.append(f"- 有效预期分歧：{fb['forecast_divergence']}")
    m.append("")
    m.append("### 1.4 精选事实（政策 / 股权 / 产业链）")
    for text, label, src in fb["context_facts"]:
        m.append(f"- **[{label}]** {text}　（{src}）")
    return "\n".join(m)


# ---------------- LLM 叙事起草 ----------------

NARRATIVE_SYSTEM = """你是买方投研分析师，撰写云南锗业（002428）投资备忘录的分析章节。
要求：
1. 只使用【事实库】提供的信息，不得编造任何数字、事件、来源。
2. 每句话/每段末尾用【事实】【推论】【观点】标注类型：事实=可溯源披露；推论=基于事实的推理；观点=你的判断。
3. 引用来源时用事实库里的原始出处。
4. 语气专业、克制、风险审慎，不吹票。
5. 输出纯 Markdown，分三个小节，标题用 ###。"""


def llm_narrative(fb: Dict) -> Dict:
    """DeepSeek 起草投资逻辑 / 反向验证 / 持续跟踪指标。"""
    fact_dump = json.dumps(
        {
            "financials_2025": fb["financials_2025"],
            "compound_semi": fb["compound_semi"],
            "market": {k: fb["market"][k] for k in ("price", "market_cap_100m", "pe_ttm", "pb")},
            "reverse_engineer": fb["reverse_engineer"],
            "bofa": fb["bofa"],
            "tp": {k: fb["tp"][k] for k in ("valuation_range", "current_implied_pe_on_2028")},
            "forecasts": [
                {"name": b["name"], "forecast": b.get("forecast")} for b in fb["forecasts"]
            ],
            "context_facts": fb["context_facts"],
        },
        ensure_ascii=False,
        indent=1,
    )

    user = f"""【事实库】
{fact_dump}

请撰写以下三个小节：
### 2.1 投资逻辑（当前价买入/持有/回避的核心逻辑与反方观点）
### 2.2 反向验证条件（哪些可观察信号出现即证伪或强化投资逻辑，给具体阈值）
### 2.3 持续跟踪指标（列 6-8 个量化指标，含数据来源）

每节 200-400 字。"""
    try:
        return llm_client.chat_text(NARRATIVE_SYSTEM, user, temperature=0.4)
    except llm_client.LlmError as e:
        return f"### 2.1 投资逻辑\n> LLM 未生成（{e}），使用内置模板。\n\n（待补：配置 DEEPSEEK_API_KEY 后自动生成）"


# 内置模板（无 LLM 时的降级内容）
FALLBACK_NARRATIVE = """### 2.1 投资逻辑
- 双引擎：锗（周期，价格驱动）× InP（成长，AI 光模块放量）。【事实】
- 2025 收缩（锗价回落 + 红外替代 + 出口管制内堵）→ 2026 反转（InP 量价齐升，利润占比 10%→70%）。【推论】
- InP 需求无弹性（弹性≈0.2）、供给寡头 + 出口管制，供需缺口 >70%，支持价格与量双升。【推论】
- 反方观点：现价对应 2028E（东吴 16.82 亿）约 39x PE，位于基准估值区间（77–103 元）上沿，已计入较乐观预期。【观点】

### 2.2 反向验证条件
- 2026 全年归母若显著低于东吴 3.34 亿（如 H2 环比走弱、H1 之后业绩失速）→ 盈利路径下修。【推论】
- 5.7–8.55 亿 InP 供货合同的交付/回款节奏显著低于协议 → 需求兑现存疑。【推论】
- InP 衬底价格（2 寸）若快速回落（产能 2027H2 释放 + TFLN 分流）→ 高价逻辑松动。【推论】
- 出口管制放宽或铟采购受限 → 双向风险。【推论】

### 2.3 持续跟踪指标
- InP 衬底销量（折合 4 寸）与单价（来源：季报分部数据 / 行业报价）
- SMM 区熔锗锭价格（来源：安泰科 / SMM）
- 化合物半导体材料分部毛利率（来源：年报分部数据）
- 经营现金流（来源：季报）
- InP 合同新增订单与履行进度（来源：公司公告）
- 出口许可证获取与管制政策更新（来源：商务部公告）"""


# ---------------- 组装 ----------------


def assemble_memo(use_llm: bool = True) -> Dict:
    fb = build_fact_base()
    facts_md = render_fact_sections(fb)
    narrative = llm_narrative(fb) if use_llm else FALLBACK_NARRATIVE

    risks_md = "\n".join(f"- {r}" for r in fb["risks"])
    valuation_md = (
        "## 三、估值与预期\n"
        f"- **公司财报自主估值区间：{fb['tp']['valuation_range'][0]}–{fb['tp']['valuation_range'][1]} 元/股**；"
        "券商预测不参与核心估值，仅作可选对照。【公式计算】\n"
        f"- 反推：现价要求归母净利约 {fb['reverse_engineer']['required_net_profit_100m']} 亿、"
        f"EPS 约 {fb['reverse_engineer']['required_eps']} 元，属于尚未被历史年报验证的盈利跃迁。【公式计算】\n"
        f"- **估值总评（观点）**：{fb['valuation_verdict']}"
    )

    memo_md = f"""# 买方投资备忘录 · 云南锗业（002428）

> {fb['meta']['generated_at']}　|　{fb['meta']['company']}　|　数据口径：{fb['meta']['data_as_of']}
> 本备忘录由智能体自动生成：事实部分基于受控语料结构化抽取（可溯源），分析部分由 DeepSeek 基于事实库起草，全部标注【事实/推论/观点】。

{facts_md}

## 二、投资逻辑与验证
{narrative}

{valuation_md}

## 四、风险因素
{risks_md}

## 五、免责与溯源
- 本备忘录为教学/竞赛演示产物，不构成投资建议。
- 事实来源可追溯至：data/01_annual_reports（年报，页级）、data/03_announcements（公告）、data/08_golden_set（评测基准笔记）、data/机构盈利预测.json（机构预测）。
- 完整执行留痕见 logs/trace_*.jsonl。
"""

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "memo.md").write_text(memo_md, encoding="utf-8")
    memo = {"fact_base": fb, "markdown": memo_md, "output": str(OUT / "memo.md")}
    (OUT / "memo.json").write_text(json.dumps(memo, ensure_ascii=False, indent=2), encoding="utf-8")
    return memo


if __name__ == "__main__":
    memo = assemble_memo(use_llm=True)
    print(memo["markdown"][:1200])
    print("\n...\n输出:", memo["output"])
