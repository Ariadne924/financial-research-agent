# -*- coding: utf-8 -*-
"""
通过 Tushare(第三方代理 t.xiaodefa.top) 拉取云南锗业(002428)近三年日频行情，保存为 Excel。
"""
import datetime
import pandas as pd
import tushare as ts

from config import HTTP_URL, TOKEN

SYMBOL = "002428"
TS_CODE = "002428.SZ"
NAME = "云南锗业"

# 三年时间范围
end = datetime.date.today()
start = end - datetime.timedelta(days=365 * 3)
start_str = start.strftime("%Y%m%d")
end_str = end.strftime("%Y%m%d")

# 初始化并覆盖默认接口地址为第三方代理
pro = ts.pro_api(TOKEN)
if HTTP_URL:
    pro._DataApi__http_url = HTTP_URL

print(f"拉取 {NAME}({TS_CODE}) 日频数据：{start_str} ~ {end_str}")

# 1) 先小范围测试连通性
try:
    cal = pro.trade_cal(exchange="SSE", start_date="20260101", end_date="20260110")
    print(f"[连通性测试 OK] trade_cal 返回 {len(cal)} 行")
except Exception as e:
    print(f"[连通性测试 FAIL] {type(e).__name__}: {e}")
    raise

# 2) 拉取日线（原始未复权 OHLCV）
df = pro.daily(ts_code=TS_CODE, start_date=start_str, end_date=end_str)

if df is None or df.empty:
    raise RuntimeError("未获取到日线数据，请检查接口权限或参数。")

# 按日期升序
df = df.sort_values("trade_date").reset_index(drop=True)

# 列名中文化
df = df.rename(
    columns={
        "ts_code": "股票代码",
        "trade_date": "日期",
        "open": "开盘",
        "high": "最高",
        "low": "最低",
        "close": "收盘",
        "pre_close": "昨收",
        "change": "涨跌额",
        "pct_chg": "涨跌幅(%)",
        "vol": "成交量(手)",
        "amount": "成交额(千元)",
    }
)
df.insert(0, "股票名称", NAME)

print(f"共获取 {len(df)} 条记录")
print("数据范围：", df["日期"].min(), "至", df["日期"].max())
print("\n前 3 行：")
print(df.head(3).to_string(index=False))
print("\n后 3 行：")
print(df.tail(3).to_string(index=False))

out_path = r"C:\Users\Lenovo\Desktop\YG分析\云南锗业_002428_日线数据.xlsx"
df.to_excel(out_path, index=False, sheet_name="日线数据")

print(f"\n已保存 Excel 至：{out_path}")
