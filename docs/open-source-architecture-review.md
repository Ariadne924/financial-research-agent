# 开源架构对比与采用结论

本记录只写入已核对的公开设计，不把无法访问的实现细节当作事实。

## Anthropic `gl-reconciler`

核对来源：

- https://github.com/anthropics/financial-services/blob/main/plugins/agent-plugins/gl-reconciler/agents/gl-reconciler.md
- https://github.com/anthropics/financial-services/blob/main/plugins/agent-plugins/gl-reconciler/skills/gl-recon/SKILL.md
- https://github.com/anthropics/financial-services/blob/main/plugins/agent-plugins/gl-reconciler/skills/break-trace/SKILL.md

其对账流程的关键做法是：先把两侧数据统一到相同粒度和类型，再做完整外连接；把结果分成匹配、金额差异、数量差异、时间差异、单边记录等有类型的差异桶；根因只作为待验证假设；修复后由独立检查重新核对，并保留人工签字边界。

本项目采用或强化的对应设计：

- `numeric_match` 负责单位、数量级和披露精度归一，不把字符串相等当成数值相等。
- `ValidatorAgent` 输出逐字段、有类型的检查，并把结果写入 `reconciliation_checks`，供置信度汇总。
- 计算者与核验者分离；validator 不修改上游估值结果。
- 后续批量财报勾稽可增加 `severity`、`owner`、`recommended_action`，但不应把未经证实的根因写成事实。

## JoelLewis `volatility-modeling`

核对来源：

- https://github.com/JoelLewis/finance_skills/blob/main/plugins/wealth-management/skills/volatility-modeling/SKILL.md

公开技能说明将 EWMA、GARCH 和隐含波动率分开处理；GARCH 从 (1,1) 起步，并显式检查 `alpha + beta < 1`、长期方差、冲击半衰期和多步预测。仓库脚本实现未在本次核对中成功读取，因此这里不声称其具体代码结构。

本项目的采用建议：

- 风险模块应拆成纯数值模型层与 agent 解释层，延续 `calc_tools` 的确定性边界。
- 先实现可测试的 GARCH(1,1) 参数与平稳性契约，再考虑更高阶模型。
- GARCH 属于风险智能体，不进入 DCF 的估值假设或 CoVe；两个模块只通过结构化风险摘要通信。
