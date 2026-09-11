# 基本面分析 Benchmark v1

## 目的

本基准不是固定工作流，也不要求模型暴露私有思维链。它规定每次基本面研究在形成
完整结论前必须留下十个可观察、可核验的方向声明；工具顺序和后续延伸问题仍由
Agent 自主决定。

每个方向只能进入四种终态：

- `satisfied`：证据支持且未发现关键异常；必须绑定真实 evidence id。
- `concern`：已发现异常或风险；必须绑定真实 evidence id。
- `unknown`：已检查但证据不足；必须写明缺口，不允许臆测。
- `not_applicable`：确实不适用；必须写明原因。

十项全部被考虑后，Agent 才取得“自主延伸”资格；只要仍有 `unknown`，运行结果就
只能是部分完成，不能伪装成完整基本面判断。

## 指标框架

| 必查方向 | 核心指标或问题 | 典型证据 |
|---|---|---|
| 口径与来源质量 | 期间、单位、币种、合并范围、审计意见、追溯调整 | 年报首页、审计报告、会计政策 |
| 业务与行业驱动 | 收入/毛利构成、量价、产能利用率、客户集中度、行业供需 | 分部披露、经营讨论、行业一手数据 |
| 增长与盈利能力 | 收入增速、毛利率、营业/净利率、EPS、ROE、ROA、ROIC、杜邦分解 | 可比期三表与同业披露 |
| 营运效率 | 应收/存货/应付周转天数、现金转换周期、资产周转率 | 资产负债表及明细附注 |
| 盈利与现金流质量 | OCF/净利润、FCF、应计比率、扣非占比、补贴、减值 | 利润表、现金流量表、非经常损益附注 |
| 资产负债与融资韧性 | 流动/速动/现金比率、负债率、净债务/EBITDA、利息保障、到期结构 | 借款、债券、担保与承诺附注 |
| 资本配置与回报 | Capex/收入、Capex/折旧、ROIC-WACC、分红、回购/增发、并购回报 | 在建工程、募集资金、并购与分红公告 |
| 估值与市场预期 | PE/PB/PS/EV-EBITDA、FCF收益率、历史分位、DCF区间与隐含增长 | 带时点行情、可比公司、来源化估值假设 |
| 治理、股权与利益冲突 | 控制人、国资、质押、董监高变动、关联交易、机构关联、预测误差 | 股东/质押/治理披露及独立机构证据 |
| 风险、反证与缺口 | 风险驱动、传导机制、受影响指标、领先指标、反证条件、矛盾证据 | 公司风险披露、外部一手材料、反向证据 |

框架依据包括 [CFA 2026 Financial Analysis Techniques](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/financial-analysis-techniques)、
[CFA 2026 Evaluating Quality of Financial Reports](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/evaluating-quality-financial-reports)、
[CFA 2026 Industry and Competitive Analysis](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/industry-and-competitive-analysis)、
[CFA 2026 Capital Investments and Capital Allocation](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/capital-investments-and-capital-allocation)、
[CFA 2026 Market-Based Valuation](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/market-based-valuation-price-enterprise-value-multiples)，
并吸收了中国证监会 [2025 年度财务报告会计监管报告](https://www.csrc.gov.cn/csrc/c100028/c7652148/content.shtml)
对收入确认、金融工具、长期股权投资、资产减值和研发支出的重点关注。

## Golden Set 设计

`tests/golden_set/fundamental_analysis.v1.json` 将评测拆成两组可观察标签：

- CFQA 风格任务标签：事实提取、枚举、比较计算、判断核验、推理分析。
- MRMR 风格证据标签：文本/表格/图片模态、可替代证据组、跨来源证据和困难负例。

首版包含 3 个意图、9 种自然语言问法，覆盖全部 10 个必查方向：

1. 业绩增长与现金质量；
2. 业务/行业驱动与估值隐含预期；
3. 机构评级利益冲突证据缺失时的拒答边界。

Golden Set 与 RAG 索引物理分离，人工标准答案不会进入检索语料。当前版本是契约与
回归骨架，不代表模型在未知公司上的准确率；后续人工标注应扩展到财报附注、分部、
股东质押、会计口径变化、报告纠错、OCR 噪声和跨期冲突材料。

## 运行产物

每次智能体运行会在 `logs/runs/<run_id>/benchmark.json` 保存：覆盖率、未检查维度、
证据不足维度、非法 evidence id、重复/未知维度，以及是否允许完整结论和自主延伸。
同一内容也进入 `events.jsonl` 的 `benchmark` 事件，便于复盘和比赛现场审计。
