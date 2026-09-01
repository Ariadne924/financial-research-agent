# ADR-0004：采用有界单智能体编排，而非继续扩展固定流水线

- 状态：Accepted
- 日期：2026-08-31

## 背景

竞赛要求至少一个大语言模型作为核心推理引擎，并完整记录信息检索、工具调用、计算与报告生成。原 `agent/pipeline.py` 能稳定批处理年报，但任务路径固定，无法根据问题选择工具，也没有核验失败后的重规划，因此不能单独证明“智能体”能力。

## 决策

在现有确定性模块之上增加一个 LangGraph 单智能体状态机：`plan → execute → compose → verify → replan/finish`。公共边界限定为：

1. `ResearchAgent.run(task) -> RunResult`
2. `ToolRegistry.execute(call) -> ToolResult`
3. `EvidenceVerifier.verify(claims, evidence) -> VerificationReport`

LLM 是在线模式的任务规划、重规划和研究表达引擎；财务提取、公式计算、估值与文件读写保持确定性。工具调用只允许从注册表选择，参数和结果使用 Pydantic 校验。循环最多两轮，避免失控执行。

项目内 Skill 作为版本化研究约束加载，每次运行记录文件 SHA-256。任务、计划、工具结果、核验结果和最终清单按 run ID 独立保存。未配置 LLM 时允许确定性演示，但必须标记 `deterministic_demo`。

## 后果

- 优点：现场可见真正的任务分解、工具选择、失败核验和重规划；每次运行可复算、可审计。
- 优点：保留既有高准确率财务代码，不让 LLM 直接计算关键数字。
- 代价：新增 LangGraph/Pydantic 直接依赖和运行产物管理。
- 边界：v1 只接入研究快照与估值工具；新文件解析、新闻检索和报告质量评分随后按同一契约接入。

