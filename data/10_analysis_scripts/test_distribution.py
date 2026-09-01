# -*- coding: utf-8 -*-
"""
检验云南锗业近三年日涨跌幅是否偏离正态（尖峰 / 厚尾）。
纯 pandas 实现，不依赖 scipy。
"""
import math
import pandas as pd

df = pd.read_excel(
    r"C:\Users\Lenovo\Desktop\YG分析\云南锗业_002428_日线数据.xlsx",
    sheet_name="前复权数据",
)
pct = df["涨跌幅(%)"].dropna()

n = len(pct)
mean = pct.mean()
std = pct.std(ddof=1)
skew = pct.skew()          # 偏度
ex_kurt = pct.kurt()       # 超额峰度（正态=0，>0 尖峰，<0 平峰）
kurt = ex_kurt + 3         # 实际峰度

# Jarque-Bera：JB = n/6 * (S^2 + K^2/4)，K 为超额峰度；JB ~ 卡方(2)
jb_stat = n / 6.0 * (skew ** 2 + ex_kurt ** 2 / 4.0)
# 卡方分布自由度 2 的生存函数 S(x) = exp(-x/2)
jb_p = math.exp(-jb_stat / 2.0)

tail_ratio = (pct.abs() > 2 * std).mean() * 100  # |z|>2σ 占比，正态理论约 4.55%

print("=" * 56)
print(f"样本量 n          = {n}")
print(f"均值             = {mean:+.4f} %")
print(f"标准差(样本)      = {std:.4f} %")
print(f"偏度 skewness     = {skew:+.4f}   (正态=0；>0 右偏，<0 左偏)")
print(f"超额峰度 ex.kurt  = {ex_kurt:+.4f}   (正态=0；>0 尖峰/厚尾)")
print(f"实际峰度 kurtosis = {kurt:.4f}   (正态=3)")
print("-" * 56)
print(f"Jarque-Bera 统计量 = {jb_stat:.4f}")
print(f"Jarque-Bera p 值   = {jb_p:.3e}")
print(f"尾部占比(|z|>2σ)   = {tail_ratio:.2f} %   (正态理论约 4.55%)")
print("=" * 56)

print("\n结论：")
print(f"  偏度     {skew:+.3f}  ->  " +
      ("右偏（大涨日略多于大跌日）" if skew > 0.1 else ("左偏（大跌日更多）" if skew < -0.1 else "近似对称")))
print(f"  超额峰度 {ex_kurt:+.3f}  ->  " +
      ("尖峰厚尾（leptokurtic，极端涨跌比正态理论更多）" if ex_kurt > 0.5
       else ("近似正态峰" if ex_kurt > -0.5 else "平峰")))
if jb_p < 0.05:
    print(f"  JB 检验 p={jb_p:.2e} < 0.05  ->  显著拒绝正态假设（存在尖峰/厚尾）")
else:
    print(f"  JB 检验 p={jb_p:.3f} >= 0.05  ->  不能拒绝正态假设")
