# 金融投研智能体 · Financial Research AI Agent

> 2026 北京市大学生金融人工智能竞赛项目。
> 输入一个 A 股公司代码，自动产出**可交互、可溯源、可复现**的买方视角公司基本面分析报告。
> 旗舰标的：**云南锗业（002428）**。

## 定位

面向**买方投研**的公司基本面分析全链路智能体，对齐竞赛选题 2（财报分析）/ 3（产业链）/ 4（估值建模）/ 6（买方投资备忘录）。

## 核心决策（2026-08-30 锁定）

- **LLM**：DeepSeek 主引擎（国产），R1 负责推理/长链任务，Qwen/GLM 按模块分流 → 多模型编排
- **反推券商假设**：预采集公开机构数据（目标价/评级/EPS 摘要）→ 估值模型反推隐含假设 → 2026 实际业绩交叉验证；不依赖券商全文
- **数据环境**：封闭/半封闭，预采集快照 + 来源/日期留痕，运行时离线可复现
- 详见 `PRD.md` §4.5 / §6.4 / §7

## 目录结构（对应 PRD §6.2）

```
agent/          Agent 编排框架、工作流
tools/          Tool 定义与实现（解析、计算、检索、图谱、估值、事件）
prompts/        Prompt 模板
skills/         技能（若有）
mcp/            MCP 服务（可选）
computation/    纯计算模块（财务计算、估值模型、敏感性）
web/            前端展示
logs/           溯源日志
config/         依赖、运行说明、API 配置
data/           受控语料库（见 data/README.md）
```

## 状态

- [x] PRD v1.1 定稿
- [x] 语料库 v1 入库（data/，51 个文件）
- [x] **核心引擎 MVP**：5 份年报（2021–2025）解析 → 财务字段抽取 → 计算 → 溯源日志，已跑通
- [x] **DeepSeek 接入 + LLM 交叉校验**：5 年年报抽取全部判定"一致"（0 问题）
- [x] **自主估值 v2**：五年财报事实 → 派生指标 → 财务质量降级 PE/PB → 三情景价值 → 市场隐含要求；券商仅作可选对照
- [x] **FCFF DCF v1**：假设一致性核验 → 逐年 FCFF → 来源化 WACC → EV/股权桥 → 三情景 + 5×5 敏感性；负现金流不强行包装成目标价
- [x] **报告生成 v1**（买方备忘录）：规则组装事实（零幻觉可溯源）+ DeepSeek 起草叙事（投资逻辑/反向验证/跟踪指标），事实/推论/观点全程标注
- [x] **Web 研究工作台 v1.4**：10 页签 + Agent 运行证据 + PE 历史位置 + DCF + 子公司利润 Treemap + 权威媒体时间线 + 原始 PDF 页核验
- [x] **智能体编排 v1**：LangGraph 有界状态机 + Pydantic 契约 + DeepSeek 核心规划/重规划 + 白名单 Tool + Skill 版本哈希 + 运行 manifest
- [x] **数值防幻觉关卡**：统一 `agent.calc_tools` 纯函数 + `CalculationRef` 运行时证明 + 精度/币种/数量级感知的 `ValidatorAgent`
- [ ] 项目计划书（PDF）+ 介绍视频（10/18 截止，草稿已出）

## 首次安装

支持 Python 3.11 或 3.12。Windows PowerShell 从零安装：

```powershell
.\scripts\setup.ps1
```

脚本创建项目内 `.venv`，先安装带哈希校验的 `requirements.lock`，再安装同样带哈希校验的开发工具锁。部署或仅运行演示可用 `.\scripts\setup.ps1 -RuntimeOnly`。系统 Python 只用于创建虚拟环境，后续命令不会依赖全局包。

不要把 API Key 写进源码；复制 `config/.env.example` 为 `config/.env` 后填写。未配置 Key 时，确定性解析、计算与已有研究快照仍可离线展示，LLM 复核和叙事生成会降级。

## 统一开发入口

```powershell
# 环境、Python 版本、关键文件与依赖预检
.\dev.ps1 check

# 离线单元/契约测试 + Streamlit 冒烟测试
.\dev.ps1 test

# 源码格式约束、Flake8 静态检查、凭据扫描、pip check、编译和全部测试
.\dev.ps1 quality

# 核心财报 pipeline / Web 工作台
.\dev.ps1 pipeline
.\dev.ps1 web
```

首次启用 LLM 前，复制示例配置并只在本地填写密钥：

```powershell
Copy-Item config\.env.example config\.env
```

`config/.env`、Streamlit secrets、日志、缓存和虚拟环境均被忽略。没有密钥时测试、质量门、确定性计算与已有快照展示仍可离线运行。

## 里程碑

| 阶段 | 时间 | 目标 |
|---|---|---|
| 设计定稿 | 8/29–9/10 | PRD、选型、语料库 v1 |
| 核心引擎 MVP | 9/10–9/30 | 财报解析 + 财务计算跑通 |
| 模块扩展 | 10/1–10/11 | 估值/图谱/前端/报告；报名 |
| 初赛材料 | 10/12–10/18 | 计划书 + 视频（10/18 提交） |
| 决赛打磨 | 10/19–11/20 | 完整系统、稳定性、答辩 |
| 决赛 | 11 月底 | 现场演示 + 答辩 |

## 投研智能体运行闭环

项目不再把固定 pipeline 伪装成智能体。`agent.research_agent.ResearchAgent` 使用 LangGraph 执行 `plan → execute → compose → verify → replan/finish` 有界循环；LLM 负责规划、矛盾处理和研究表达，PDF 提取、财务计算与估值仍由确定性工具完成。所有工具必须在 `ToolRegistry` 白名单中注册并通过 Pydantic 参数契约。

运行结果保存到 `logs/runs/<run_id>/`，包含 `task.json`、`plan.json`、`tool_calls.jsonl`、`model_calls.jsonl`、`verification.json` 与 `manifest.json`。项目内三套运行时 Skill 位于 `skills/`；每次运行记录其 SHA-256，确保提示约束可定位、可比较。配置 `DEEPSEEK_API_KEY` 后使用 `llm_core` 模式；未配置时明确标记为 `deterministic_demo`，只用于离线复现，不声称使用了 LLM 推理。

当前智能体工具覆盖研究快照、相对估值和 FCFF DCF 产物。DCF Skill 强制区分事实、推论与观点，并拒绝把波动率、GARCH、择时或早期预警混入估值模块。下一阶段将把“新 PDF 入库与提取”“新闻检索”和“质量评分”逐项纳入同一工具契约，而不是继续扩展独立页面。

`agent/` 是唯一智能体包。持久化到结构化 `AgentResult.answer` 的数值必须来自 `agent.calc_tools`，并绑定函数名、输入、结果和 answer 路径组成的 `CalculationRef`；缺少证明或结果不一致时，`BaseAgent.run()` 自动降级为 `partial`。跨智能体数值交接由 `ValidatorAgent` 调用 `numeric_match` 核验，分别报告数值错误、币种错误和数量级错误，不让 LLM 通过自然语言自行判断“差不多相等”。

## Web 研究工作台

Web 端以“研究快照”为稳定输入接口，核心财务产物损坏时会阻止展示，估值或备忘录未生成时则局部降级。首个页签“智能体任务”用于现场演示任务、计划、工具、证据核验与运行清单；其余页签作为研究结果审阅工作台。“模型与预测”展示三情景三表、机械校验、证据边界并提供公式工作簿下载。

## 三表模型与评测

模型输入位于 data/model，确定性构建产物位于 logs/output/model_package。当前覆盖 2023A–2025A 历史期和 2026E–2028E 核心预测期；公式工作簿为适配五列模板额外延伸至 2030E。运行模型与评测单元测试可验证模型 seam、迁移能力和黄金集，evaluation.json 给出样本数、数值准确率、引用页准确率与字段覆盖率。

主工作簿为 logs/output/model_package/formula/banker_formula_workbook.xlsx。它包含 16 张审阅表、1201 条公式、可见 Checks 和逐单元格引用。当前状态严格标为 screen-grade：所有预测驱动均为集中假设，估值只将其作为交叉验证，不能据此声称决策级目标价。模型契约见 docs/model-data-dictionary.md，比赛缺口见 docs/phase5-model-readiness.md。

自主估值 v2 的核心计算不读取券商预测：它从 2021–2025 年报复算 EPS、每股净资产、毛利率、净利率、ROE 与现金转换，并结合盈利/现金流稳定性生成保守、基准和乐观情景。前端已展示真实日度 PE(TTM) 曲线和现有样本期分位；当前覆盖不足 3 年，因此 3 年/5 年分位保持禁用，而不是用短样本冒充长期分位。`data/机构盈利预测.json` 缺失时估值仍完整运行；存在时只展示独立对照。

FCFF DCF 由 `python -m computation.dcf` 生成 `logs/output/dcf.json`。模型逐年展示 `EBIT×(1-T)+D&A-Capex-ΔNWC`、折现因子、终值和 EV 到股权价值桥；WACC 拆出无风险利率、ERP、Beta、债务成本、税率和市场资本结构。每个输入都在 `data/dcf_assumptions.v1.json` 中声明来源、截至日期、分类和置信度。当前 Beta、标准化税率和永续增长边界仍有低置信输入，显式预测期仅三年，因此状态严格限制为 `screen-grade`。当末期 FCFF 非正时，系统不会直接套用戈登模型；只有 ROIC 能支持增长时才使用已披露的 NOPAT 再投资归一化，否则终值标记为不可用。

子公司利润页读取版本化年报披露数据并显示正负利润 Treemap、控制性质依据和补贴披露缺口；不会把子公司净利润机械加总为归母净利润。权威媒体页只消费白名单元数据缓存，可通过 `python -m tools.news_fetcher` 使用公开 RSS 元数据接口增量更新。完整口径见 `docs/iteration-pe-subsidiary-news.md`。

股东时间序列位于 `data/shareholders.v1.json`，当前覆盖 2025Q3、2025 年报及 2026Q1。分类只采用报告披露性质：国有持股展示可验证下限，香港中央结算仅作为陆股通名义持有人代理；跌出前十标记为“后续持仓未知”，不能解释为清仓。质押模块只评估压力暴露，报告未披露质押价格或平仓线时不计算爆仓概率。

产业链数据位于 `data/research_graph.v1.json`，使用版本化的节点、传导边和证据引用契约。每条边必须声明正向/负向/双向影响、投资推论、可观测指标及至少一个证据 ID；页面既提供交互图，也提供不依赖颜色和悬浮操作的表格降级。

“结论证据”页通过统一 `Claim` 接口核对核心产业链结论：PDF 引用必须给出真实页码并按需渲染原页，Markdown 引用必须命中真实章节标题；无法精确命中时只标注文件级定位，绝不生成伪摘录。维护图谱时应先把材料放入受控 `data/` 语料，再补证据引用，最后运行 `.\dev.ps1 quality` 验证路径、页码、章节和界面契约。

Windows 用户也可双击 `start_web.bat`；脚本优先使用 `.venv`，找不到 Python 时会给出明确安装提示。

## 依赖升级

```powershell
.\scripts\setup.ps1 -UpgradeLocks
.\dev.ps1 quality
```

`requirements.in` / `requirements-dev.in` 是直接依赖升级源，`requirements.lock` / `requirements-dev.lock` 是安装权威。不要手工只改某个锁文件。联网依赖漏洞审计使用 `.\.venv\Scripts\python -m pip_audit -r requirements.lock --disable-pip --no-deps --progress-spinner off`；CI 会独立执行该步骤，日常质量门不依赖网络。

技术决定记录在 [ADR-0001](docs/adr/0001-python-runtime-and-locks.md)、[ADR-0002](docs/adr/0002-company-fundamentals-valuation.md)、[ADR-0003](docs/adr/0003-formula-first-three-statement-model.md) 与 [ADR-0004](docs/adr/0004-bounded-research-agent.md)。第三方使用范围见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 架构判断

当前不建议用 Java 重写后端。项目的主要依赖与风险集中在 Python 的 PDF/数据处理生态、确定性计算以及 Streamlit 演示链；Java 迁移会引入双语言数据契约、部署和回归成本，且不能解决当前前端耦合与产物校验问题。若未来出现明确的高并发服务化需求、组织已有成熟 Java 平台，或 Python 运行性能经基准测试成为瓶颈，再以稳定的研究快照接口作为迁移 seam 评估局部服务化。

## 尚未完成

- 当前 `Claim` 契约覆盖核心产业链投资推论；备忘录中的全部自由叙事尚未逐句结构化，不能宣称所有段落都已结论级定位。
- 图谱数据目前由研究者维护并经契约校验；后续可在不改变 v1 展示接口的前提下接入自动抽取与人工审核流水线。
- PDF 证据按需渲染精确原页，尚未提供浏览器原生 PDF 阅读器中的页内高亮。
- 黄金集目前只有 6 个高价值样本；需扩展到附注、分部、冲突识别和 OCR 噪声场景。
