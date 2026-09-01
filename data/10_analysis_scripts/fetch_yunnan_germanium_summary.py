# -*- coding: utf-8 -*-
"""
云南锗业(002428.SZ) 行情与相对表现数据汇总脚本（Tushare 官方接口）

输出 Excel（多 sheet）：
  说明        —— 运行信息与数据来源
  行情快照    —— 最新价/日期、总股本、流通股本、总市值、流通市值、换手率、成交额、PE/PB
  区间涨跌幅  —— 近1月/3月/12月涨跌幅（云南锗业 vs 沪深300 vs 有色金属 vs 半导体材料，含超额收益）
  每日明细    —— 每日 OHLCV + 成交额 + 换手率 + 市值
  机构持仓汇总 —— 前十大股东中非自然人（机构）持股最新两期对比
  前十大股东 / 前十大流通股东 —— 最新两期明细与增减/新进/退出

同时生成一张「相对表现对比图」（近12个月，基期=100）。

Token 读取优先级：环境变量 TUSHARE_TOKEN > 同目录 config.py 的 TOKEN。
不同接口积分门槛不同（daily 120分 / daily_basic 120分 / index_daily、sw_daily、
institute_hold、top10_floatholders 2000分起），没权限的接口会打印 [跳过] 并跳过，
不影响其余数据。

用法：
  1. 在 config.py 填入 TOKEN
  2. python fetch_yunnan_germanium_summary.py
"""
import datetime
import os
import sys

import pandas as pd
import tushare as ts

TS_CODE = "002428.SZ"
NAME = "云南锗业"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_XLSX = os.path.join(BASE_DIR, "云南锗业_002428_汇总.xlsx")
OUT_PNG = os.path.join(BASE_DIR, "云南锗业_相对表现对比.png")

# 回看窗口：420 个自然日，保证覆盖近12个月（约252个交易日）
END_DATE = datetime.date.today()
START_DATE = END_DATE - datetime.timedelta(days=420)
START_STR = START_DATE.strftime("%Y%m%d")
END_STR = END_DATE.strftime("%Y%m%d")

# 区间窗口：交易日数
WINDOWS = {"近1月": 21, "近3月": 63, "近12月": 252}

# 半导体材料指数候选（用于 2000 积分权限可用的 index_daily）
SEMI_CANDIDATES = [
    ("中证半导体材料设备(931743.CSI)", "931743.CSI"),
    ("中证全指半导体产品与设备(H30184.CSI)", "H30184.CSI"),
]


def get_token():
    token = os.environ.get("TUSHARE_TOKEN", "").strip()
    if not token:
        try:
            import config as _cfg
            token = getattr(_cfg, "TOKEN", "").strip()
        except ImportError:
            pass
    if not token:
        sys.exit(
            "未找到 Tushare token：请在 config.py 的 TOKEN 填入，"
            "或设置环境变量 TUSHARE_TOKEN。"
        )
    return token


def init_pro():
    token = get_token()
    pro = ts.pro_api(token)  # 默认官方地址 https://api.tushare.pro
    try:
        import config as _cfg
        url = getattr(_cfg, "HTTP_URL", "").strip()
        if url:
            pro._DataApi__http_url = url
            print(f"[配置] 使用自定义接口地址：{url}")
    except ImportError:
        pass
    return pro


pro = init_pro()


def safe_call(desc, func):
    """调用 Tushare 接口；失败（无权限/网络）时打印提示并返回 None，不中断脚本。"""
    try:
        df = func()
        if df is None or df.empty:
            print(f"[跳过] {desc}：返回为空（可能无权限或数据未更新）")
            return None
        print(f"[OK]   {desc}：{len(df)} 行")
        return df
    except Exception as e:
        print(f"[跳过] {desc}：{type(e).__name__}: {str(e)[:120]}")
        return None


def get_close_series(df):
    """日频 df -> 升序收盘价 Series（丢掉缺失值并重置索引）。"""
    df = df.sort_values("trade_date").reset_index(drop=True)
    close = pd.to_numeric(df["close"], errors="coerce").dropna()
    return close.reset_index(drop=True)


def period_ret(close, n):
    """区间涨跌幅(%)：最后一根收盘 / 往前第 n 根收盘 - 1。数据不足返回 None。"""
    if close is None or len(close) <= n:
        return None
    return round((close.iloc[-1] / close.iloc[-1 - n] - 1) * 100, 2)


def discover_first(keyword, prefer_kw=None, exclude_kw=None):
    """按名称在 index_basic 里搜索指数，返回第一个匹配的 ts_code；找不到返回 None。"""
    try:
        df = pro.index_basic(name=keyword, fields="ts_code,name")
    except Exception as e:
        print(f"[提示] index_basic 搜索「{keyword}」不可用：{type(e).__name__}: {str(e)[:80]}")
        return None
    if df is None or df.empty:
        return None
    df = df.copy()
    if prefer_kw:
        mask = df["name"].str.contains(prefer_kw, na=False)
        if mask.any():
            df = df[mask]
    if exclude_kw:
        df = df[~df["name"].str.contains(exclude_kw, na=False)]
    return df["ts_code"].iloc[0] if not df.empty else None


def try_indices(label, attempts):
    """attempts: [(描述, 返回 df 的可调用)]，按顺序尝试，返回 (收盘Series, 最终描述) 或 (None, None)。"""
    for desc, fn in attempts:
        df = safe_call(desc, fn)
        if df is not None and not df.empty:
            return get_close_series(df), desc
    return None, None


# =====================================================================
# 1. 拉取股票数据
# =====================================================================
print(f"\n=== 拉取 {NAME}({TS_CODE})：{START_STR} ~ {END_STR} ===")

stock_info = safe_call("股票基本信息 stock_basic",
                       lambda: pro.stock_basic(
                           ts_code=TS_CODE,
                           fields="ts_code,name,area,industry,market,list_date,total_share,float_share"))

daily = safe_call("日线行情 daily",
                  lambda: pro.daily(ts_code=TS_CODE, start_date=START_STR, end_date=END_STR))
if daily is None:
    sys.exit("日线行情为空，无法继续。请确认 token 有效且 daily 接口有权限（需 120 积分）。")

dbasic = safe_call("每日指标 daily_basic",
                   lambda: pro.daily_basic(ts_code=TS_CODE, start_date=START_STR, end_date=END_STR))

# =====================================================================
# 2. 基准指数
# =====================================================================
print("\n=== 基准指数 ===")

benchmarks = {}
bdesc = {}

benchmarks["沪深300"], bdesc["沪深300"] = try_indices("沪深300", [
    ("沪深300 index_daily", lambda: pro.index_daily(
        ts_code="000300.SH", start_date=START_STR, end_date=END_STR)),
])

benchmarks["有色金属"], bdesc["有色金属"] = try_indices("有色金属", [
    ("申万有色金属 sw_daily(801050.SI)", lambda: pro.sw_daily(
        ts_code="801050.SI", start_date=START_STR, end_date=END_STR)),
])
if benchmarks["有色金属"] is None:
    code = discover_first("有色金属", prefer_kw="有色", exclude_kw="申万")
    if code:
        benchmarks["有色金属"], bdesc["有色金属"] = try_indices("有色金属", [
            (f"有色金属指数 index_daily({code})", lambda: pro.index_daily(
                ts_code=code, start_date=START_STR, end_date=END_STR)),
        ])

semi_code = discover_first("半导体材料", prefer_kw="材料")
if not semi_code:
    semi_code = discover_first("半导体", prefer_kw="材料|设备")
semi_attempts = []
if semi_code:
    semi_attempts.append((f"半导体材料指数 index_daily({semi_code})",
                          lambda: pro.index_daily(
                              ts_code=semi_code, start_date=START_STR, end_date=END_STR)))
for _label, _code in SEMI_CANDIDATES:
    semi_attempts.append((f"{_label} index_daily({_code})",
                          lambda: pro.index_daily(
                              ts_code=_code, start_date=START_STR, end_date=END_STR)))
benchmarks["半导体材料"], bdesc["半导体材料"] = try_indices("半导体材料", semi_attempts)

# =====================================================================
# 3. Sheet1 行情快照
# =====================================================================
print("\n=== 行情快照 ===")

d1 = daily.sort_values("trade_date").reset_index(drop=True)
last = d1.iloc[-1]

info = {}
name_disp = NAME
if stock_info is not None and not stock_info.empty:
    r = stock_info.iloc[0]
    info = {k: r.get(k) for k in ("name", "industry", "area", "list_date",
                                  "total_share", "float_share")}
    name_disp = r.get("name") or NAME

snap = [
    ["股票代码", TS_CODE],
    ["股票名称", name_disp],
    ["所属行业", info.get("industry", "")],
    ["上市日期", info.get("list_date", "")],
    ["最新交易日", str(last["trade_date"])],
    ["最新收盘价(元)", last["close"]],
    ["当日涨跌幅(%)", last["pct_chg"]],
    ["当日成交量(手)", last["vol"]],
    ["当日成交额(亿元)", round(last["amount"] / 1e5, 3) if pd.notna(last["amount"]) else None],
    ["区间最高价(元)", round(d1["high"].max(), 2)],
    ["区间最低价(元)", round(d1["low"].min(), 2)],
]

if dbasic is not None and not dbasic.empty:
    dbb = dbasic.sort_values("trade_date").reset_index(drop=True)
    bl = dbb.iloc[-1]
    snap.append(["最新交易日(指标口径)", str(bl["trade_date"])])
    snap.append(["换手率(%)", bl.get("turnover_rate")])
    snap.append(["量比", bl.get("volume_ratio")])
    ts_share = bl.get("total_share")
    fs_share = bl.get("float_share")
    snap.append(["总股本(亿股)", round(ts_share / 1e4, 4) if pd.notna(ts_share) else None])
    snap.append(["流通股本(亿股)", round(fs_share / 1e4, 4) if pd.notna(fs_share) else None])
    total_mv = bl.get("total_mv")
    circ_mv = bl.get("circ_mv")
    snap.append(["总市值(亿元)", round(total_mv / 1e4, 2) if pd.notna(total_mv) else None])
    snap.append(["流通市值(亿元)", round(circ_mv / 1e4, 2) if pd.notna(circ_mv) else None])
    snap.append(["PE(TTM)", round(bl.get("pe_ttm"), 2) if pd.notna(bl.get("pe_ttm")) else None])
    snap.append(["PB", round(bl.get("pb"), 2) if pd.notna(bl.get("pb")) else None])
else:
    # 兜底：用 stock_basic 的股本（静态值）
    if info.get("total_share") is not None:
        snap.append(["总股本(亿股)", round(info["total_share"] / 1e4, 4)])
        snap.append(["流通股本(亿股)", round(info["float_share"] / 1e4, 4)])
    snap.append(["换手率/市值/PE", "daily_basic 无权限或为空，未获取"])

snap_df = pd.DataFrame(snap, columns=["指标", "数值"])
for _, row in snap_df.iterrows():
    print(f"  {row['指标']}：{row['数值']}")

# =====================================================================
# 4. Sheet2 区间涨跌幅 + 超额收益
# =====================================================================
print("\n=== 区间涨跌幅 ===")

stock_close = get_close_series(daily)

rows = [["云南锗业", stock_close]]
for k, v in benchmarks.items():
    if v is not None:
        rows.append([k, v])

ret_table = pd.DataFrame({"标的": [r[0] for r in rows]})
for wlabel, n in WINDOWS.items():
    ret_table[wlabel + "涨跌幅(%)"] = [period_ret(r[1], n) for r in rows]

excess_rows = []
for k, v in benchmarks.items():
    if v is None:
        continue
    row = {"标的": f"超额收益(云南锗业-{k})"}
    for wlabel, n in WINDOWS.items():
        s = period_ret(stock_close, n)
        b = period_ret(v, n)
        row[wlabel + "涨跌幅(%)"] = round(s - b, 2) if (s is not None and b is not None) else None
    excess_rows.append(row)
if excess_rows:
    ret_table = pd.concat([ret_table, pd.DataFrame(excess_rows)], ignore_index=True)

print(ret_table.to_string(index=False))

# =====================================================================
# 5. Sheet3 每日明细
# =====================================================================
detail = d1[["trade_date", "open", "high", "low", "close", "pre_close",
             "pct_chg", "vol", "amount"]].copy()
detail = detail.rename(columns={
    "trade_date": "日期", "open": "开盘", "high": "最高", "low": "最低",
    "close": "收盘", "pre_close": "昨收", "pct_chg": "涨跌幅(%)",
    "vol": "成交量(手)", "amount": "成交额(千元)",
})
detail["成交额(亿元)"] = (detail["成交额(千元)"] / 1e5).round(3)

if dbasic is not None and not dbasic.empty:
    dbb = dbasic.sort_values("trade_date").reset_index(drop=True)
    extra_cols = [c for c in ("turnover_rate", "volume_ratio", "total_mv", "circ_mv")
                  if c in dbb.columns]
    if extra_cols:
        extra = dbb[["trade_date"] + extra_cols].rename(columns={
            "trade_date": "日期", "turnover_rate": "换手率(%)", "volume_ratio": "量比",
            "total_mv": "总市值(万元)", "circ_mv": "流通市值(万元)",
        })
        detail = detail.merge(extra, on="日期", how="left")
        detail["总市值(亿元)"] = (detail["总市值(万元)"] / 1e4).round(2)
        detail["流通市值(亿元)"] = (detail["流通市值(万元)"] / 1e4).round(2)
        detail = detail.drop(columns=["总市值(万元)", "流通市值(万元)"])

print(f"\n每日明细共 {len(detail)} 行")

# =====================================================================
# 6. Sheet4/5 机构持仓
# =====================================================================
print("\n=== 机构持仓 ===")

inst_summary = None
top10h_table = None
top10h = safe_call("前十大股东 top10_holders",
                   lambda: pro.top10_holders(ts_code=TS_CODE,
                                             start_date=START_STR, end_date=END_STR))
if top10h is not None and not top10h.empty:
    top10h = top10h.copy()
    top10h["end_date"] = top10h["end_date"].astype(str)
    h_eds = sorted(top10h["end_date"].drop_duplicates().tolist())
    h_cur, h_prev = h_eds[-1], (h_eds[-2] if len(h_eds) >= 2 else None)

    # 前十大股东明细（最新两期）
    h_rows = []
    for ed in (h_cur, h_prev):
        if ed is None:
            continue
        sub = top10h[top10h["end_date"] == ed].sort_values(
            "hold_amount", ascending=False).head(10)
        for i, r in sub.reset_index(drop=True).iterrows():
            chg = r.get("hold_change")
            h_rows.append({
                "报告期": ed,
                "排名": i + 1,
                "股东名称": r["holder_name"],
                "持股(万股)": round(float(r["hold_amount"]) / 1e4, 2),
                "占总股本(%)": r["hold_ratio"],
                "占流通股本(%)": r.get("hold_float_ratio"),
                "股东类型": r.get("holder_type"),
                "较上期变动(万股)": round(float(chg) / 1e4, 2)
                                   if pd.notna(chg) else None,
            })
    top10h_table = pd.DataFrame(h_rows)
    print(f"前十大股东：最新期 {h_cur}"
          + (f"，上期 {h_prev}" if h_prev else "（仅一期）"))

    # 机构(非自然人)持仓汇总：最新两期对比
    inst_rows = []
    for ed in (h_cur, h_prev):
        if ed is None:
            continue
        sub = top10h[top10h["end_date"] == ed]
        htype = sub["holder_type"].fillna("未知").astype(str)
        inst = sub[htype != "自然人"]
        nat = sub[htype == "自然人"]
        inst_rows.append({
            "报告期": ed,
            "前十股东中机构家数": int(len(inst)),
            "机构持股合计(万股)": round(inst["hold_amount"].sum() / 1e4, 2),
            "机构占总股本(%)": round(inst["hold_ratio"].sum(), 2),
            "自然人占总股本(%)": round(nat["hold_ratio"].sum(), 2),
        })
    if len(inst_rows) == 2:
        latest, prev = inst_rows[0], inst_rows[1]  # 循环顺序：最新在前
        inst_rows.append({
            "报告期": f"{prev['报告期']} → {latest['报告期']}",
            "前十股东中机构家数": None,
            "机构持股合计(万股)": round(latest["机构持股合计(万股)"] - prev["机构持股合计(万股)"], 2),
            "机构占总股本(%)": round(latest["机构占总股本(%)"] - prev["机构占总股本(%)"], 2),
            "自然人占总股本(%)": round(latest["自然人占总股本(%)"] - prev["自然人占总股本(%)"], 2),
        })
    inst_summary = pd.DataFrame(inst_rows)
    print(inst_summary.to_string(index=False))

top10_table = None
top10 = safe_call("前十大流通股东 top10_floatholders",
                  lambda: pro.top10_floatholders(ts_code=TS_CODE,
                                                 start_date=START_STR, end_date=END_STR))
if top10 is not None and not top10.empty:
    top10 = top10.copy()
    top10["end_date"] = top10["end_date"].astype(str)
    ed_list = sorted(top10["end_date"].drop_duplicates().tolist())
    cur_ed, prev_ed = ed_list[-1], (ed_list[-2] if len(ed_list) >= 2 else None)
    cur = top10[top10["end_date"] == cur_ed]
    prev_map = (top10[top10["end_date"] == prev_ed]
                .set_index("holder_name") if prev_ed else None)
    rows10 = []
    for i, r in cur.reset_index(drop=True).iterrows():
        name = r["holder_name"]
        cur_hold_w = round(float(r["hold_amount"]) / 1e4, 2)
        prev_hold_w = (round(float(prev_map.loc[name]["hold_amount"]) / 1e4, 2)
                       if (prev_map is not None and name in prev_map.index) else None)
        chg = None
        state = "新进"
        if prev_hold_w is not None:
            chg = round(cur_hold_w - prev_hold_w, 2)
            state = "增持" if chg > 0 else ("减持" if chg < 0 else "不变")
        rows10.append({
            "排名": i + 1,
            "股东名称": name,
            f"持股(万股)@{cur_ed}": cur_hold_w,
            f"持股比例(%)@{cur_ed}": r["hold_ratio"],
            "较上期变动(万股)": chg,
            "状态": state,
        })
    top10_table = pd.DataFrame(rows10)
    print(f"前十大流通股东：最新期 {cur_ed}"
          + (f"，上期 {prev_ed}" if prev_ed else "（仅一期）"))
    if prev_map is not None:
        exited = [n for n in prev_map.index if n not in set(cur["holder_name"].values)]
        if exited:
            print("退出前十股东：", "、".join(exited))

# =====================================================================
# 7. 相对表现对比图（近12个月，基期=100）
# =====================================================================
print("\n=== 相对表现对比图 ===")

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt  # noqa: E402

font_manager.fontManager.addfont(r"C:\Windows\Fonts\simhei.ttf")
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

ACCENT = "#2a78d6"    # 云南锗业（强调）
GRAY = "#898781"      # 基准指数
INK = "#0b0b0b"
SECONDARY = "#52514e"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
SURFACE = "#fcfcfb"

W = min(len(stock_close), 252)
x = list(range(W))

fig, ax = plt.subplots(figsize=(11, 6))
fig.patch.set_facecolor(SURFACE)
ax.set_facecolor(SURFACE)

for name, close in benchmarks.items():
    if close is None:
        continue
    s = close.iloc[-W:]
    y = (s / s.iloc[0] * 100).to_numpy()
    ax.plot(x, y, color=GRAY, lw=1.3, ls="--", zorder=2)
    ax.annotate(name, (x[-1], y[-1]), textcoords="offset points", xytext=(6, 0),
                va="center", color=SECONDARY, fontsize=9)

s = stock_close.iloc[-W:]
y = (s / s.iloc[0] * 100).to_numpy()
ax.plot(x, y, color=ACCENT, lw=2.3, zorder=3)
ax.annotate(f"云南锗业  {y[-1]:.1f}", (x[-1], y[-1]), textcoords="offset points",
            xytext=(8, 0), va="center", color=INK, fontsize=10)

dates = pd.to_datetime(d1["trade_date"].astype(str)).tail(W).tolist()
ax.axhline(100, color=AXIS, lw=1.0, alpha=0.9)
ax.grid(axis="y", color=GRID, lw=0.8)
ax.set_axisbelow(True)
for sp in ("top", "right", "left"):
    ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color(AXIS)
ax.tick_params(axis="both", colors=SECONDARY, labelsize=9)
ax.set_xticks([0, W - 1])
ax.set_xticklabels([dates[0].strftime("%Y-%m-%d"), dates[-1].strftime("%Y-%m-%d")])
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, pos: f"{int(v)}"))
ax.set_title(f"{NAME} 相对表现：近12个月（基期=100）",
             color=INK, fontsize=13, pad=12)
ax.set_ylabel("相对收益（基期=100）", color=SECONDARY, fontsize=9)
fig.tight_layout()
fig.savefig(OUT_PNG, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
plt.close(fig)
print("已生成对比图：", OUT_PNG)

# =====================================================================
# 8. 写入 Excel
# =====================================================================
print("\n=== 写入 Excel ===")

readme = pd.DataFrame([
    ["股票", f"{NAME}({TS_CODE})"],
    ["数据来源", "Tushare（第三方代理 t.xiaodefa.top，token 见 config.py）"],
    ["数据区间", f"{d1['trade_date'].iloc[0]} ~ {d1['trade_date'].iloc[-1]}"],
    ["拉取时间", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
    ["区间口径", "近1月≈21个交易日 / 近3月≈63个交易日 / 近12月≈252个交易日"],
    ["基准-沪深300", bdesc.get("沪深300", "未获取") or "未获取"],
    ["基准-有色金属", bdesc.get("有色金属", "未获取") or "未获取"],
    ["基准-半导体材料", bdesc.get("半导体材料", "未获取") or "未获取"],
    ["说明", "机构持仓来自前十大股东中非自然人持股；无权限的接口会[跳过]，不影响其余数据。"],
], columns=["项目", "内容"])

with pd.ExcelWriter(OUT_XLSX, engine="openpyxl") as writer:
    readme.to_excel(writer, sheet_name="说明", index=False)
    snap_df.to_excel(writer, sheet_name="行情快照", index=False)
    ret_table.to_excel(writer, sheet_name="区间涨跌幅", index=False)
    detail.to_excel(writer, sheet_name="每日明细", index=False)

    if inst_summary is not None:
        inst_summary.to_excel(writer, sheet_name="机构持仓汇总", index=False)
    else:
        pd.DataFrame({"提示": ["代理未提供机构持股接口，已用前十大股东中非自然人持股替代"]}) \
            .to_excel(writer, sheet_name="机构持仓汇总", index=False)

    if top10h_table is not None:
        top10h_table.to_excel(writer, sheet_name="前十大股东", index=False)

    if top10_table is not None:
        top10_table.to_excel(writer, sheet_name="前十大流通股东", index=False)
    else:
        pd.DataFrame({"提示": ["top10_floatholders 无权限或为空，未获取"]}) \
            .to_excel(writer, sheet_name="前十大流通股东", index=False)

print("已保存 Excel：", OUT_XLSX)
print("\n全部完成。")
