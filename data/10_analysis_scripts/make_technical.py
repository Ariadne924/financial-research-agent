# -*- coding: utf-8 -*-
"""
云南锗业(002428.SZ) 技术面分析：
  1) 涨跌幅 均值/中位数/众数（验证右偏）
  2) 趋势与位置
  3) 量价配合
  4) 均线系统（MA5/20/60）
  5) 相对强弱（vs 上证指数）
"""
import datetime
import numpy as np
import pandas as pd
import tushare as ts
import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from config import HTTP_URL, TOKEN

font_manager.fontManager.addfont(r"C:\Windows\Fonts\simhei.ttf")
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

TS_CODE = "002428.SZ"
NAME = "云南锗业"
BASE = r"C:\Users\Lenovo\Desktop\YG分析"

pro = ts.pro_api(TOKEN)
if HTTP_URL:
    pro._DataApi__http_url = HTTP_URL

# ---- 读取前复权数据 ----
df = pd.read_excel(BASE + r"\云南锗业_002428_日线数据.xlsx", sheet_name="前复权数据")
df["日期"] = pd.to_datetime(df["日期"].astype(str))
df = df.sort_values("日期").reset_index(drop=True)
close = df["收盘"]
pct = df["涨跌幅(%)"]
vol = df["成交量(手)"]

print("=" * 60)
print("0) 右偏实证：均值 / 中位数 / 众数")
mean_v = pct.mean()
median_v = pct.median()
hist, edges = np.histogram(pct, bins=60)
mode_v = (edges[hist.argmax()] + edges[hist.argmax() + 1]) / 2  # 众数（直方图峰值区间中点）
print(f"   众数(直方图峰值) ≈ {mode_v:+.3f} %")
print(f"   中位数          = {median_v:+.3f} %")
print(f"   均值            = {mean_v:+.3f} %")
print(f"   关系：众数 < 中位数 < 均值  ->  {mode_v < median_v < mean_v}  （右偏典型特征）")

print("\n" + "=" * 60)
print("1) 趋势与位置（近三年，前复权）")
lo, hi = close.min(), close.max()
lo_date = df.loc[close.idxmin(), "日期"].date()
hi_date = df.loc[close.idxmax(), "日期"].date()
cur = close.iloc[-1]
pos = (cur - lo) / (hi - lo) * 100
print(f"   区间最低 {lo:.2f} 元 ({lo_date})")
print(f"   区间最高 {hi:.2f} 元 ({hi_date})")
print(f"   当前收盘 {cur:.2f} 元，处于区间 {pos:.0f}% 分位（距高点回撤 {(hi-cur)/hi*100:.1f}%）")

print("\n" + "=" * 60)
print("2) 均线系统（MA5 / MA20 / MA60，前复权）")
for m in [5, 20, 60]:
    df[f"MA{m}"] = close.rolling(m).mean()
ma5, ma20, ma60 = df["MA5"].iloc[-1], df["MA20"].iloc[-1], df["MA60"].iloc[-1]
print(f"   MA5  = {ma5:.2f}   价格{'在上方' if cur>ma5 else '在下方'}  {((cur/ma5-1)*100):+.1f}%")
print(f"   MA20 = {ma20:.2f}   价格{'在上方' if cur>ma20 else '在下方'}  {((cur/ma20-1)*100):+.1f}%")
print(f"   MA60 = {ma60:.2f}   价格{'在上方' if cur>ma60 else '在下方'}  {((cur/ma60-1)*100):+.1f}%")
if ma5 > ma20 > ma60:
    arrange = "多头排列（MA5>MA20>MA60，趋势向上）"
elif ma5 < ma20 < ma60:
    arrange = "空头排列（MA5<MA20<MA60，趋势向下）"
else:
    arrange = "均线交织（震荡，趋势不明）"
print(f"   -> {arrange}")

print("\n" + "=" * 60)
print("3) 量价配合")
vol20 = vol.rolling(20).mean().iloc[-1]
vol60 = vol.rolling(60).mean().iloc[-1]
vol_all = vol.mean()
up_vol = df.loc[pct > 0, "成交量(手)"].mean()
down_vol = df.loc[pct < 0, "成交量(手)"].mean()
print(f"   近20日均量 {vol20:,.0f} 手   /   近60日均量 {vol60:,.0f} 手   /   全期均量 {vol_all:,.0f} 手")
print(f"   上涨日均量 {up_vol:,.0f} 手   /   下跌日均量 {down_vol:,.0f} 手   (比值 {up_vol/down_vol:.2f})")
print(f"   解读：{'上涨放量、下跌缩量（资金净流入特征，偏强）' if up_vol > down_vol else '下跌放量、上涨缩量（资金净流出特征，偏弱）'}")

print("\n" + "=" * 60)
print("4) 相对强弱（vs 上证指数 000001.SH）")
s = df["日期"].min().strftime("%Y%m%d")
e = df["日期"].max().strftime("%Y%m%d")
idx = pro.index_daily(ts_code="000001.SH", start_date=s, end_date=e)
idx = idx.sort_values("trade_date")
idx["trade_date"] = pd.to_datetime(idx["trade_date"])
merged = pd.merge(
    df[["日期", "收盘"]], idx[["trade_date", "close"]],
    left_on="日期", right_on="trade_date", how="inner",
)
merged = merged.sort_values("日期")
stock_ret = merged["收盘"].iloc[-1] / merged["收盘"].iloc[0] - 1
idx_ret = merged["close"].iloc[-1] / merged["close"].iloc[0] - 1
print(f"   云南锗业 区间累计涨跌  {stock_ret*100:+.1f}%")
print(f"   上证指数 区间累计涨跌  {idx_ret*100:+.1f}%")
print(f"   超额收益（相对上证）   {(stock_ret-idx_ret)*100:+.1f} 个百分点")
print("=" * 60)

# ---- 图1：收盘价 + 均线 + 成交量 ----
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 8), sharex=True,
                               gridspec_kw={"height_ratios": [3, 1]})
ax1.plot(df["日期"], close, color="#1f2937", lw=1.2, label="收盘价")
for m, c in [(5, "#f59e0b"), (20, "#2563eb"), (60, "#dc2626")]:
    ax1.plot(df["日期"], df[f"MA{m}"], color=c, lw=1.0, label=f"MA{m}")
ax1.set_title(f"{NAME}({TS_CODE}) 前复权收盘价与均线")
ax1.set_ylabel("价格(元)")
ax1.legend(loc="upper left", ncol=4, frameon=False)
ax1.grid(alpha=0.25)

colors = ["#ef4444" if v > 0 else "#10b981" for v in pct]
ax2.bar(df["日期"], vol, color=colors, width=1.0)
ax2.set_ylabel("成交量(手)")
ax2.grid(alpha=0.25)
fig.tight_layout()
p1 = BASE + r"\云南锗业_技术面_价格均线.png"
fig.savefig(p1, dpi=140, bbox_inches="tight")
plt.close(fig)
print("\n已生成：", p1)

# ---- 图2：相对强弱（归一化对比）----
fig, ax = plt.subplots(figsize=(13, 5))
norm_stock = merged["收盘"] / merged["收盘"].iloc[0] * 100
norm_idx = merged["close"] / merged["close"].iloc[0] * 100
ax.plot(merged["日期"], norm_stock, color="#dc2626", lw=1.4, label=f"{NAME}")
ax.plot(merged["日期"], norm_idx, color="#6b7280", lw=1.2, label="上证指数")
ax.axhline(100, color="#9ca3af", lw=0.8, ls="--")
ax.set_title(f"{NAME} vs 上证指数（区间归一化 =100）")
ax.set_ylabel("归一化净值")
ax.legend(loc="upper left", frameon=False)
ax.grid(alpha=0.25)
fig.tight_layout()
p2 = BASE + r"\云南锗业_技术面_相对强弱.png"
fig.savefig(p2, dpi=140, bbox_inches="tight")
plt.close(fig)
print("已生成：", p2)
print("\n技术面分析完成。")
