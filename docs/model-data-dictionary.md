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
