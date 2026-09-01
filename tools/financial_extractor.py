# -*- coding: utf-8 -*-
"""财务字段提取 Tool。

策略（对应 PRD §4.1 财报解析）：
1. 规则提取（离线、确定、可复现）：
   - 年报「主要会计数据」页表格 → 头部财务指标。
     兼容三种布局：①标签+数值同行（2025）②标签行无单位、数值在下一行（2021）
     ③标签在 col1、仅当年值（2022）
   - 「营业收入构成」页表格 → 分行业/分产品/分地区构成（业务构成饼图数据源）
   - 「占公司营业收入或营业利润10%以上」页 → 分部毛利率
2. LLM 校验（可选，配置 DEEPSEEK_API_KEY 后启用）：抽取结果交 DeepSeek 交叉校验。

每字段带 value / unit / source_page / method / label，满足「事实/推论/观点」溯源要求。
"""

import json
import re
from typing import Dict, List, Optional

from tools.pdf_parser import ParsedPdf
from tools import llm_client

# ---------------- 工具 ----------------


def _norm(s: str) -> str:
    """去掉所有空白（含换行），用于标签/名称归一匹配。"""
    return re.sub(r"\s+", "", s or "")


def _num(s) -> Optional[float]:
    """解析数值：去千分位、去 %。空/占位符返回 None。"""
    if s is None:
        return None
    s = str(s).replace(",", "").strip()
    if s in ("", "--", "-", "—", "N/A", "不适用"):
        return None
    try:
        return float(s.rstrip("%"))
    except ValueError:
        return None


# ---------------- 头部财务指标（主要会计数据） ----------------

# (标签, 字段名, 单位)，按长度降序匹配（长标签优先）
HEADLINE_LABELS = [
    ("归属于上市公司股东的扣除非经常性损益的净利润", "net_profit_deducted", "元"),
    ("归属于上市公司股东的净利润", "net_profit_attr", "元"),
    ("归属于上市公司股东的净资产", "net_assets_attr", "元"),
    ("经营活动产生的现金流量净额", "op_cash_flow", "元"),
    ("营业收入", "revenue", "元"),
    ("总资产", "total_assets", "元"),
    ("基本每股收益", "basic_eps", "元/股"),
    ("稀释每股收益", "diluted_eps", "元/股"),
    ("加权平均净资产收益率", "weighted_roe", "%"),
]

_UNIT_SUFFIX = {"元": "（元）", "元/股": "（元/股）", "%": ""}


def _label_forms(label: str, unit: str):
    """标签的候选完整形式：原样 或 原样+单位后缀。"""
    return [label, label + _UNIT_SUFFIX[unit]]


def _match_label_full(buffer: str) -> Optional[tuple]:
    """buffer 是否完整匹配某个标签。返回 (字段名, 单位) 或 None。"""
    for label, key, unit in HEADLINE_LABELS:
        if buffer in _label_forms(label, unit):
            return key, unit
    return None


def _is_label_prefix(buffer: str) -> bool:
    """buffer 是否是某个标签（含单位形式）的前缀。用于跨行累积标签片段。"""
    if not buffer:
        return False
    return any(
        form.startswith(buffer)
        for label, key, unit in HEADLINE_LABELS
        for form in _label_forms(label, unit)
    )


def _row_parts(row: List) -> tuple:
    """拆行 -> (标签片段, 数值列表)。数值单元格（含 % 结尾）不并入标签。"""
    frags, nums = [], []
    for c in row:
        s = (c or "").strip()
        if not s:
            continue
        if s.endswith("%") or re.match(r"^[-+]?[\d,]+(\.\d+)?$", s):
            n = _num(s)
            if n is not None:
                nums.append(n)
        else:
            frags.append(s)
    return _norm("".join(frags)), nums


def extract_headline(parsed: ParsedPdf) -> Dict:
    """从「主要会计数据」页表格提取头部财务指标。

    兼容四种布局：
    - 标签+数值同行（2025）
    - 标签行无数值、数值在下一行（2021）
    - 标签在 col1、仅当年值（2022）
    - 标签跨两行拆分（2022：『归属于上市公司股东/的净利润（元）』）
    """
    page_no = parsed.find_page("主要会计数据")
    result = {"source": "主要会计数据", "source_page": page_no, "fields": {}}
    if not page_no:
        result["error"] = "未找到『主要会计数据』页"
        return result

    page = parsed.page(page_no)
    for table in page.tables:
        rows = table
        if not any(_is_label_prefix(_norm(c)) for row in rows for c in row if c):
            continue  # 不是财务指标表

        # 阶段一：定位每个标签及标签起始行（跨行累积片段）
        matches = []  # (key, unit, start_row)
        buffer, start_row = "", None
        for i, row in enumerate(rows):
            frag, _ = _row_parts(row)
            if frag:
                if not buffer:
                    start_row = i
                buffer += frag
            full = _match_label_full(buffer)
            if full:
                matches.append((full[0], full[1], start_row))
                buffer, start_row = "", None
            elif not _is_label_prefix(buffer):
                buffer, start_row = "", None

        # 阶段二：为每个标签就近取数值（从起始行向下，遇新标签行停止）
        for key, unit, start_row in matches:
            nums = []
            for r in range(start_row, len(rows)):
                frag_r, nums_r = _row_parts(rows[r])
                if r > start_row and frag_r:
                    break
                nums.extend(nums_r)
                if len(nums) >= 4:
                    break
            if nums:
                result["fields"][key] = {
                    "value": nums[0],  # 当年
                    "prev": nums[1] if len(nums) > 1 else None,
                    "yoy": nums[2] if len(nums) > 2 else None,  # 增减 %
                    "unit": unit,
                    "source_page": page_no,
                    "method": "rule",
                    "label": "事实",
                }
            else:
                result["fields"][key] = {
                    "error": "未匹配到数值",
                    "source_page": page_no,
                    "method": "rule",
                }
        break  # 只处理第一张财务指标表
    return result


# ---------------- 分部构成（营业收入构成，表格优先） ----------------

_SECTION_KW = {"分行业": "industry", "分产品": "product", "分地区": "region", "分销售模式": "mode"}


def _row_marker(row: List) -> Optional[str]:
    """在行的任一列找分节标记（兼容合并单元格导致的列错位）。"""
    for c in row:
        n = _norm(c or "")
        if n in _SECTION_KW:
            return _SECTION_KW[n]
    return None


def _row_name(row: List) -> Optional[str]:
    """取行名称：第一个非数字、非标记的单元格（兼容名称列错位）。"""
    for c in row:
        s = (c or "").strip()
        if not s:
            continue
        if s.endswith("%") or re.match(r"^[-+]?[\d,]+(\.\d+)?$", s):
            continue
        n = _norm(s)
        if n and n not in _SECTION_KW:
            return n
    return None


def _row_to_segment(row: List) -> Optional[Dict]:
    """把表格一行转为分部条目：按是否 % 结尾区分金额/占比（不依赖列索引，
    以兼容合并单元格导致的列错位）。"""
    amts, pcts = [], []
    for c in row[1:]:
        s = (c or "").strip()
        if not s:
            continue
        if s.endswith("%"):
            pcts.append(_num(s))
        else:
            n = _num(s)
            if n is not None:
                amts.append(n)
    if not amts:
        return None
    return {
        "revenue": amts[0],  # 2025 金额
        "pct_2025": pcts[0] if pcts else None,
        "revenue_prev": amts[1] if len(amts) > 1 else None,
        "pct_2024": pcts[1] if len(pcts) > 1 else None,
        "yoy_pct": None,  # 表格通常不含同比；待文本/LLM 补充
    }


def _region_from_text(parsed: ParsedPdf, page_no: int) -> List[Dict]:
    """分地区可能跨页（如 page20 结尾是『分地区』，page21 开头才是数据）。
    用文本行级分节解析补齐。"""
    text = parsed.page(page_no).text
    next_text = parsed.page(page_no + 1).text if page_no < len(parsed.pages) else ""
    combined = text + "\n" + next_text

    # 取第一个『分地区』到『分销售模式』之间（行级精确匹配）
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
    out, active = [], False
    for ln in lines:
        if _norm(ln) == "分地区":
            active = True
            continue
        if _norm(ln) == "分销售模式":
            break
        if not active:
            continue
        m = re.match(
            r"^(.*?)\s+(\d[\d,]*(?:\.\d+)?)\s+([\d.]+%)\s+(\d[\d,]*(?:\.\d+)?)\s+([\d.]+%)\s+([-+]?[\d.]+%)?\s*$",
            ln,
        )
        if m:
            name, v25, p25, v24, p24, yoy = m.groups()
            out.append(
                {
                    "type": "region",
                    "name": name.strip(),
                    "revenue": _num(v25),
                    "pct_2025": _num(p25),
                    "revenue_prev": _num(v24),
                    "pct_2024": _num(p24),
                    "yoy_pct": _num(yoy) if yoy else None,
                    "unit": "元",
                    "source_page": page_no,
                    "method": "rule",
                    "label": "事实",
                }
            )
    return out


def extract_segments(parsed: ParsedPdf) -> Dict:
    """从「营业收入构成」页表格提取分行业/分产品（及文本补分地区）。"""
    page_no = parsed.find_page("营业收入构成")
    result = {"source": "营业收入构成", "source_page": page_no, "segments": []}
    if not page_no:
        result["error"] = "未找到『营业收入构成』页"
        return result

    page = parsed.page(page_no)
    current = None
    seen_region = False
    for table in page.tables:
        for row in table:
            if not row:
                continue
            marker = _row_marker(row)
            if marker:
                current = marker
                seen_region = seen_region or (current == "region")
                continue
            if current is None:
                continue
            name = _row_name(row)
            if not name:
                continue
            data = _row_to_segment(row)
            if data:
                result["segments"].append(
                    {
                        "type": current,
                        "name": name,
                        "unit": "元",
                        "source_page": page_no,
                        "method": "rule",
                        "label": "事实",
                        **data,
                    }
                )

    # 分地区若未在表格中（跨页），从文本补齐
    if not seen_region:
        result["segments"].extend(_region_from_text(parsed, page_no))
    return result


# ---------------- 分部毛利率（占营业收入10%以上页） ----------------


def extract_gross_margins(parsed: ParsedPdf) -> Dict:
    """提取分部毛利率。

    用『毛利率』列标题精确定位毛利率表——部分年份该页同时含营业收入构成表
    （金额/占比），仅按关键词定位会抽错。找不到则诚实返回空。
    """
    result = {"source": "毛利率明细", "source_page": None, "gross_margins": []}

    gm_page, gm_table = None, None
    for page in parsed.pages:
        for table in page.tables:
            head = table[:3]
            if any(_norm((cell or "")) == "毛利率" for row in head for cell in row):
                gm_page, gm_table = page.num, table
                break
        if gm_page:
            break
    if not gm_page:
        result["error"] = "未找到含『毛利率』列的表格（该年可能未按分部披露毛利率）"
        return result
    result["source_page"] = gm_page

    current = None
    for row in gm_table:
        if not row:
            continue
        marker = _row_marker(row)
        if marker:
            current = marker
            continue
        if current not in ("industry", "product"):
            continue
        name = _row_name(row)
        if not name:
            continue
        nums = [_num(c) for c in row[1:] if c]
        nums = [x for x in nums if x is not None]
        if len(nums) >= 3:  # 营业收入 | 营业成本 | 毛利率
            result["gross_margins"].append(
                {
                    "type": current,
                    "name": name,
                    "revenue": nums[0],
                    "cost": nums[1],
                    "gross_margin_pct": nums[2],
                    "rev_yoy_pct": nums[3] if len(nums) > 3 else None,
                    "cost_yoy_pct": nums[4] if len(nums) > 4 else None,
                    "gm_yoy_pct": nums[5] if len(nums) > 5 else None,
                    "unit": "元",
                    "source_page": gm_page,
                    "method": "rule",
                    "label": "事实",
                }
            )
    return result


# ---------------- 汇总 + LLM 校验 ----------------


def extract_all(parsed: ParsedPdf, use_llm: bool = True) -> Dict:
    """对一份年报做完整提取，返回统一财务字段表。"""
    result = {
        "report": {
            "path": parsed.path,
            "parser": parsed.parser,
            "is_scan": parsed.is_scan,
            "pages": len(parsed.pages),
        },
        "headline": extract_headline(parsed),
        "segments": extract_segments(parsed),
        "gross_margins": extract_gross_margins(parsed),
        "llm_verification": None,
    }
    if use_llm and llm_client.settings.has_llm():
        try:
            result["llm_verification"] = _verify_with_llm(parsed, result)
        except llm_client.LlmError as e:
            result["llm_verification"] = {"error": str(e)}
    return result


def _verify_with_llm(parsed: ParsedPdf, extracted: Dict) -> Dict:
    """把抽取结果 + 关键页原文交给 DeepSeek 交叉校验（字段核对/补漏）。"""
    page_no = extracted["headline"].get("source_page")
    if not page_no:
        return {"note": "无主要会计数据页，跳过"}
    page_text = parsed.page(page_no).text[:4000]
    fields_summary = {k: v.get("value") for k, v in extracted["headline"].get("fields", {}).items()}
    system = (
        "你是严谨的财务数据核查员。对比『抽取结果』与『年报原文』，找出错误或遗漏。只输出 JSON。"
    )
    user = f"""请核对以下抽取是否与原文一致。
【抽取结果】{json.dumps(fields_summary, ensure_ascii=False)}
【年报原文（第{page_no}页）】
{page_text}
输出格式: {{"verdict":"一致/有出入","issues":[{{"field":"字段","expected":数值,"extracted":数值,"reason":"原因"}}],"missing":["未抽到的字段"]}}
"""
    data = llm_client.chat_json(system, user, model=llm_client.settings.MODEL_MAIN)
    return {"model": llm_client.settings.MODEL_MAIN, "result": data}
