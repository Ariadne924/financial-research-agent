# -*- coding: utf-8 -*-
"""
拉取云南锗业(002428.SZ)三年前复权日线数据：
  1) 追加保存到 Excel 的第二个 sheet「前复权数据」
  2) 用 matplotlib/mplfinance 生成中文可视化图表
"""
import datetime
import pandas as pd
import tushare as ts

import matplotlib
matplotlib.use("Agg")  # 无 GUI 环境，直接写文件
from matplotlib import font_manager, pyplot as plt
import mplfinance as mpf
from config import HTTP_URL, TOKEN

# ---- 中文字体（不配置则中文显示为方框）----
font_manager.fontManager.addfont(r"C:\Windows\Fonts\simhei.ttf")
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

TS_CODE = "002428.SZ"
NAME = "云南锗业"
BASE = r"C:\Users\Lenovo\Desktop\YG分析"

end = datetime.date.today()
start = end - datetime.timedelta(days=365 * 3)
start_str = start.strftime("%Y%m%d")
end_str = end.strftime("%Y%m%d")

pro = ts.pro_api(TOKEN)
if HTTP_URL:
    pro._DataApi__http_url = HTTP_URL

print(f"拉取 {NAME} 前复权日线：{start_str} ~ {end_str}")

# 1) 前复权日线
df = ts.pro_bar(api=pro, ts_code=TS_CODE, adj="qfq",
                start_date=start_str, end_date=end_str)

if df is None or df.empty:
    print("[警告] pro_bar 前复权为空，回退用未复权日线")
    df = pro.daily(ts_code=TS_CODE, start_date=start_str, end_date=end_str)
    if df is None or df.empty:
        raise RuntimeError("未获取到任何日线数据")

df = df.sort_values("trade_date").reset_index(drop=True)
df["trade_date"] = pd.to_datetime(df["trade_date"])
print(f"共 {len(df)} 条，范围 {df['trade_date'].min().date()} ~ {df['trade_date'].max().date()}")

# 2) 追加到 Excel（第二个 sheet）
xlsx = BASE + r"\云南锗业_002428_日线数据.xlsx"
excel_cols = {
    "ts_code": "股票代码", "trade_date": "日期", "open": "开盘", "high": "最高",
    "low": "最低", "close": "收盘", "pre_close": "昨收", "change": "涨跌额",
    "pct_chg": "涨跌幅(%)", "vol": "成交量(手)", "amount": "成交额(千元)",
}
excel_df = df.rename(columns=excel_cols)
excel_df.insert(0, "股票名称", NAME)
excel_df["日期"] = excel_df["日期"].dt.strftime("%Y%m%d")

try:
    with pd.ExcelWriter(xlsx, engine="openpyxl", mode="a", if_sheet_exists="replace") as w:
        excel_df.to_excel(w, sheet_name="前复权数据", index=False)
    print("已写入 Excel sheet「前复权数据」")
except PermissionError:
    alt = BASE + r"\云南锗业_002428_前复权日线.xlsx"
    excel_df.to_excel(alt, index=False, sheet_name="前复权数据")
    print(f"[提示] 原 Excel 被占用，前复权数据已另存为独立文件：{alt}")

# 3) K 线图（前复权，含 MA5/20/60 + 成交量），红涨绿跌
mpf_df = df[["trade_date", "open", "high", "low", "close", "vol"]].copy()
mpf_df.columns = ["Date", "Open", "High", "Low", "Close", "Volume"]
mpf_df = mpf_df.set_index("Date")

mc = mpf.make_marketcolors(up="red", down="green", edge="inherit",
                           wick="inherit", volume="inherit")
style = mpf.make_mpf_style(base_mpf_style="yahoo", marketcolors=mc, rc={
    "font.sans-serif": ["SimHei"], "axes.unicode_minus": False})

kline_path = BASE + r"\云南锗业_K线图.png"
mpf.plot(
    mpf_df, type="candle", mav=(5, 20, 60), volume=True,
    title=f"{NAME}({TS_CODE}) 前复权日K线（近三年）",
    ylabel="价格(元)", ylabel_lower="成交量(手)",
    style=style, figratio=(16, 9), figscale=1.4,
    savefig=dict(fname=kline_path, dpi=150, bbox_inches="tight"),
)
print("已生成 K 线图：", kline_path)

# 4) 涨跌幅分布直方图
pct = df["pct_chg"].dropna()
fig, ax = plt.subplots(figsize=(10, 5))
ax.hist(pct, bins=60, color="#3b82f6", edgecolor="white", alpha=0.85)
ax.axvline(0, color="#9ca3af", linewidth=1, linestyle="--")
ax.set_title(f"{NAME}({TS_CODE}) 近三年日涨跌幅分布")
ax.set_xlabel("涨跌幅(%)")
ax.set_ylabel("天数")
ax.grid(axis="y", alpha=0.25)
mean_v = pct.mean()
ax.text(0.98, 0.95, f"均值 {mean_v:.2f}%", transform=ax.transAxes,
        ha="right", va="top", fontsize=11,
        bbox=dict(boxstyle="round", fc="white", ec="#e5e7eb"))
fig.tight_layout()
hist_path = BASE + r"\云南锗业_涨跌幅分布.png"
fig.savefig(hist_path, dpi=150, bbox_inches="tight")
plt.close(fig)
print("已生成涨跌幅分布图：", hist_path)

print("\n全部完成。")
