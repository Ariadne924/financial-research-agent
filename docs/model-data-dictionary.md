# 三表模型数据字典

| 产物 | 用途 | 核心字段 |
|---|---|---|
| 模型输入 JSON | 版本化模型输入 | issuer、sources、historicals、forecast |
| Normalized Financials Long | 可迁移长表 | issuer_id、period、statement、metric、value、unit、source_id |
| Source Index | 来源索引 | id、path、page、period、statement、evidence_label、confidence |
| QA Flags | 开放问题 | severity、area、issue、status、readiness_effect |
| Validation Checks | 机械校验 | scenario、period、area、variance、result |
| model_output.json | 应用消费契约 | historicals、scenarios、checks、manifest |
| model_citations.json | 工作簿单元格溯源 | sheet、cell、formula、source_id、evidence_label |

金额统一为亿元人民币，期间使用 FY2025 / FY2026。fact_source_reported 表示可回到披露原页；assumption_inferred / placeholder 只能用于筛选模型。破坏性变化需升主版本并提供迁移测试。

## 期间报告比较契约

`data/interim_financials.v2.json` 保存正式年度/季度/半年度披露及派生比较视图。文件名为 v1 兼容保留，原始披露金额保持人民币元，页面展示时才换算为亿元。

- `disclosures`：3、6、9 个月累计流量指标，以及独立保存的报告期末时点指标；
- `views`：Q1/Q2/Q3/Q4、H1/H2、FY 同口径视图及上年同期值；
- `formula`：Q2、Q3、Q4、H2 和现金流质量指标的确定性公式；
- `sources`：参与披露值或派生值计算的每份 PDF 与页码；
- `gaps`：预告、扫描件等整份材料不能形成正式比较的原因；
- `metric_gaps`：报告可用但某些字段未能从披露中提取的报告期、字段名与原因。此类字段必须按未知处理，不能补成 0。

季度累计口径仅对流量指标相减，例如 `2025Q3 = 2025YTD9 - 2025H1`、`2025Q4 = 2025FY - 2025YTD9`、`2025H2 = 2025FY - 2025H1`。期末现金、资产和负债等时点指标始终取报告期末披露值，不参与累计期间相减。自由现金流定义为 `CFO - Capex`；现金实现率定义为 `CFO / 归母净利润`，当分子或分母为负时必须结合符号解释。

## 模型展示指标口径

`computation.model_profile` 是前端使用的展示读模型，不改变三表底层事实。金额沿用模型产物的亿元人民币口径，比率使用小数存储、页面格式化为百分比或倍数。

- 折旧摊销：预测期优先取现金流表的 `depreciation`；历史期缺字段时使用 `期初固定资产净额 + Capex - 期末固定资产净额` 反推。该式未单独调整处置、减值和汇率影响，只能标记为 screen-grade 推论。
- 营运资本变化：预测期优先取 `change_nwc`；历史期以 `应收账款 + 存货 + 其他流动资产 - 应付账款` 的期末余额变化估算，同样属于 screen-grade 推论。
- 净债务：`有息债务 - 现金`。
- ROCE：`经营利润 / 平均投入资本`；经营利润为毛利减营业费用，投入资本为 `有息债务 + 所有者权益 - 现金`。缺期初、期末或组成字段时返回未知，不补零。
- 其他经营调整（净额）：由 `CFO - 净利润 - 折旧摊销 + 营运资本变化` 反推，只用于解释 CFO 桥，不冒充报表中的单一科目。
- ROE、营业利润率、EBITDA 利润率、资产更新率、实际税率、净债务权益比和利息保障倍数均由上述确定性字段计算；分母为 0 或输入缺失时返回未知。前端同时展示每行是披露/模型值、确定性计算还是筛选级推论。
- 为与参考 profile 对齐，现金流表还固定展示递延税款、收购/处置投资、其他投资现金流、投资活动现金流、发行/回购股份与融资活动现金流。底层产物没有独立字段时显示 `— / 待补披露`；不会以 0 代替未知，也不会从现金净变化强行拆出不存在的科目。
