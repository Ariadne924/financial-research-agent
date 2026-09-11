# 2026-09-05 工程声明与实现对齐

## 目标

消除评审可直接发现的“文档或依赖声明与实际代码不一致”，并用可执行质量门固定新的架构边界。

## 本轮改动

- 编排：确认生产实现为 Pydantic 契约驱动的自研有界循环，移除未使用的 LangGraph 直接依赖，并同步 README、PRD、ADR 与第三方清单。
- 计算层：新增 `financial_core.calculations` 作为不依赖 Agent 的确定性计算接口；`computation` 改为只依赖该接口，`agent.calc_tools` 保留为兼容适配层。
- 敏感性分析：规范实现迁入 `computation.sensitivity`，原 `agent.valuation.sensitivity` 保留兼容导出。
- 架构门禁：新增 AST 依赖测试，禁止 `financial_core/` 和 `computation/` 导入 `agent/`。
- 静态质量：以 Ruff 统一 lint 与 format，移除 Flake8/Black 的重复或失效配置；首次启用时完成全库安全自动修复和格式统一。
- 依赖：`requirements.in` 成为直接运行依赖的单一声明源，两份带哈希锁重新生成；RSS XML 改用 `defusedxml` 解析。
- 入口：PE 历史数据更新纳入 `.\dev.ps1 pe-history`，不再是文档外的孤立脚本。
- 安装：`setup.ps1 -UpgradeLocks` 会在生成新锁后重新安装，避免当前环境仍停留在旧锁。

## 验证

- `.\dev.ps1 quality`：通过。
- 单元、契约、黄金集与端到端测试：126/126 通过。
- Ruff lint 与 format：通过。
- `pip check`、`compileall`、Streamlit AppTest：通过。
- 最终声明审计：锁文件无 LangGraph/Flake8/Black；确定性金融层无 Agent 反向依赖。

## 保留边界

本轮不改变投研计算口径、模型判断或前端信息架构。LangGraph 不是永久禁止；当出现跨进程恢复、人工审批中断恢复或复杂并行图的真实需求时，再以新 ADR 和基准测试决定是否引入。
