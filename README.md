# 金融投研智能体 · Financial Research AI Agent

> 2026 北京市大学生金融人工智能竞赛项目。
> 输入一个 A 股公司代码，自动产出**可交互、可溯源、可复现**的买方视角公司基本面分析报告。
> 当前首个可复现实证样本是**云南锗业（002428）**；它不构成产品边界，后续公司通过版本化语料注册表接入。

## 定位

面向**买方投研**的公司基本面分析全链路智能体，对齐竞赛选题 2（财报分析）/ 3（产业链）/ 4（估值建模）/ 6（买方投资备忘录）。

## 核心决策（2026-08-30 锁定）

- **LLM**：DeepSeek 主引擎（国产），R1 负责推理/长链任务，Qwen/GLM 按模块分流 → 多模型编排
- **反推券商假设**：预采集公开机构数据（目标价/评级/EPS 摘要）→ 估值模型反推隐含假设 → 2026 实际业绩交叉验证；不依赖券商全文
- **数据环境**：封闭/半封闭，预采集快照 + 来源/日期留痕，运行时离线可复现
- 详见 `PRD.md` §4.5 / §6.4 / §7

## 目录结构（对应 PRD §6.2）

```
agent/          Agent 编排框架、协议、工具适配与工作流
financial_core/ 不依赖 Agent 的确定性金融计算原语
computation/    确定性模型与研究产物构建（财务、估值、敏感性）
tools/          数据解析、检索、图谱、市场数据与开发入口
skills/         4 套版本化运行时研究技能
web/            前端展示
logs/           溯源日志
config/         依赖、运行说明、API 配置
data/           受控语料库（见 data/README.md）
```

## 状态

- [x] PRD v1.1 定稿
- [x] 受控语料库持续版本化入库；新增商务部出口管制与 USGS 锗供需一手材料
- [x] **核心引擎 MVP**：10 份年报（2016–2025）与正式季报/半年报解析 → 财务字段抽取 → 计算 → 溯源日志，已跑通
- [x] **DeepSeek 接入 + LLM 交叉校验**：5 年年报抽取全部判定"一致"（0 问题）
- [x] **自主估值 v2**：五年财报事实 → 派生指标 → 财务质量降级 PE/PB → 三情景价值 → 市场隐含要求；券商仅作可选对照
- [x] **FCFF DCF v1**：假设一致性核验 → 逐年 FCFF → 来源化 WACC → EV/股权桥 → 三情景 + 5×5 敏感性；负现金流不强行包装成目标价
- [x] **报告生成 v1**（买方备忘录）：规则组装事实（零幻觉可溯源）+ DeepSeek 起草叙事（投资逻辑/反向验证/跟踪指标），事实/推论/观点全程标注
- [x] **Web 研究工作台 v1.5**：4 个顶层页签 + 结论优先回答 + 折叠运行审计 + PE 历史位置 + DCF + 子公司利润 Treemap + 权威媒体时间线 + PDF 原页核验
- [x] **智能体编排 v1**：Pydantic 契约驱动的自研有界循环 + DeepSeek 核心规划/重规划 + 白名单 Tool + Skill 版本哈希 + 运行 manifest
- [x] **模型连接韧性**：本地确定性路由不依赖模型；交互决策使用 `deepseek-chat` 与独立 30 秒/零重试预算，429/5xx、鉴权和网络错误分类提示，连续失败短时熔断；DeepSeek 不可用时自动执行确定性工具链并返回可追溯降级结果，不让前端整条任务崩溃
- [x] **数值防幻觉关卡**：统一 `agent.calc_tools` 纯函数 + `CalculationRef` 运行时证明 + 精度/币种/数量级感知的 `ValidatorAgent`
- [x] **模型评测门 v1**：连续目标 Ridge 基线 + 二分类 L2 Logistic 基线 + 扩展窗口样本外验证 + 候选模型上线门槛
- [x] **关系网络 v2**：自然语言问题 → 关系子图 → 机制/指标/反证条件/页码证据；券商一般利益披露只形成来源风险提示
- [x] **关系网络 Golden Set**：4 个意图、12 种问法，离线路由、工具链、边与证据召回均可重复评测
- [x] **多模态跨文档 RAG v2**：84 份材料全部形成可检索的版本化文档包；正文、PDF 表格、Excel 工作表与 10 张人工复核图片文字均保留页码/表号/单元格/图片定位，跨来源缺失返回部分完成
- [x] **RAG Golden Set v2**：21 个意图、63 种问法，覆盖跨页、表格、附注、图片、期间冲突和困难负例；基线 Recall@5 91.2%、MRR 0.621，引用定位率与无答案识别率 100%
- [x] **机构评级可信度 v1**：DuckDB 结构化事实库 + LangGraph 固定九节点核验；机构关联与评级失真分开判断，缺证据时返回部分完成而非臆测
- [x] **评级可信度 Golden Set v1**：4 个意图、12 种问法，离线路由、工具选择、工作流完整性、引用定位与缺口说明均可重复评测
- [x] **基本面 Benchmark v1**：十个必查方向 + 四态结论契约；3 个意图、9 种问法的 CFQA/MRMR 风格 Golden Set 覆盖证据组、困难负例与拒答边界
- [x] **可信回答底座 v1**：Evidence Contract + 只追加 Fact Ledger + 会计口径指标本体 + 关闭式发布门；无证据、事实改写、歧义口径或复核失败的候选结论不会进入最终报告
- [x] **证据编译 v1**：问题按主体/指标/期间/范围规范化，经原始问题、指标本体与文档结构多路检索后生成抽取式 `EvidenceBundle`；引用片段、来源 chunk、原文档分别留存指纹，点名发行人时不混入可比公司证据
- [x] **时间版本事实 v1**：Fact Ledger 跨运行持久化，并以披露时间解析“当时可知”的有效事实；更正值只追加并指向旧值，不覆盖历史记录，也不把独立冲突来源强行折叠成唯一最新值；缺少披露日期的事实不会进入历史截面
- [x] **多公司语料身份 seam v1**：`data/corpus_registry.v1.json` 统一登记公司名、证券代码、规范实体编号和经批准别名；检索与任务规划不再维护公司专用映射，新增规范命名的公司语料无需改动检索代码；比较问题保留全部主体，不会静默折叠成单一公司过滤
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

# Ruff 静态检查/格式校验、凭据扫描、pip check、编译和全部测试
.\dev.ps1 quality

# 核心财报 pipeline / Web 工作台
.\dev.ps1 pipeline
.\dev.ps1 web

# 重建当前风险模型数据就绪度和基线评测产物
.\dev.ps1 benchmark

# 更新 PE 历史市场数据快照（需要网络）
.\dev.ps1 pe-history

# 关系网络离线 Golden Set（无需模型 Key 或网络）
.\.venv\Scripts\python.exe -m tests.golden_set.evaluate_relationships

# 固定非敏感问题的 DeepSeek 实网可靠性基准
.\dev.ps1 model-reliability

# 重建受控语料索引 / 运行离线 RAG Golden Set
.\dev.ps1 corpus-index
.\dev.ps1 rag-eval

# 从正式年报/季报/半年报重建同口径财务与 Cash Flow 数据集
.\dev.ps1 period-financials

# 重建评级事实库 / 运行评级可信度端到端 Golden Set
.\dev.ps1 rating-index
.\dev.ps1 rating-eval
```

研究域路由由本地 harness 完成，不会在进入运行循环前额外调用一次未记录的模型解析。`LLM_DECISION_TIMEOUT` 和 `LLM_DECISION_MAX_RETRIES` 只约束交互式下一步决策，默认 30 秒且不做长重试；长报告生成仍使用通用 `LLM_TIMEOUT`。这使连接故障能够快速进入确定性降级，同时保留完整模型调用记录。可靠性基准的最新结构化结果写入 `logs/output/model_gateway_reliability.json`。

同一校园网共享：Streamlit 固定监听 `0.0.0.0:8506`。首次共享时，以管理员身份运行
`powershell -ExecutionPolicy Bypass -File scripts\enable_lan_access.ps1`，该脚本只允许
`LocalSubnet` 访问 TCP 8506，不开放任意远程地址。当前校园网地址可通过 `ipconfig`
确认；地址变化后只需把新的 `http://<校园网IPv4>:8506` 发给组员。共享结束后可按脚本
输出的命令禁用防火墙规则。

首次启用 LLM 前，复制示例配置并只在本地填写密钥：

```powershell
Copy-Item config\.env.example config\.env
```

`config/.env`、Streamlit secrets、日志、缓存和虚拟环境均被忽略。没有密钥时测试、质量门、确定性计算与已有快照展示仍可离线运行。当前主模型为 API 方式的 `deepseek-chat`，复杂推理使用 `deepseek-reasoner`；受控 RAG 的索引和检索本身已经本地离线运行。P1 不部署本地大模型，避免在未验证硬件收益前增加模型权重、显存与运维负担。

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

项目不再把固定 pipeline 伪装成智能体。`agent.research_agent.ResearchAgent` 使用 Pydantic 契约驱动的自研有界循环执行 `plan → execute → compose → verify → replan/finish`；LLM 负责规划、矛盾处理和研究表达，外壳负责白名单、预算、校验、日志与终止条件，PDF 提取、财务计算与估值仍由确定性工具完成。所有工具必须在 `ToolRegistry` 白名单中注册并通过 Pydantic 参数契约。基本面任务还必须逐项处置十个 Benchmark 方向；这是一组可观察的完成条件而非固定工具流水线，全部方向考虑后 Agent 仍可自主延伸，证据不足则明确返回部分完成。

运行结果保存到 `logs/runs/<run_id>/`，包含 `task.json`、`plan.json`、`tool_calls.jsonl`、`fact_ledger.jsonl`、`model_calls.jsonl`、`verification.json`、`benchmark.json`、`final_report.md` 与 `manifest.json`。项目内四套运行时 Skill 位于 `skills/`；每次运行记录其 SHA-256，确保提示约束可定位、可比较。配置 `DEEPSEEK_API_KEY` 后使用 `llm_core` 模式；未配置时明确标记为 `deterministic_demo`，只用于离线复现，不声称使用了 LLM 推理。指标口径和标注结构见 [基本面 Benchmark v1](docs/fundamental-benchmark-v1.md)。

当前智能体工具覆盖研究快照、受控语料证据编译、相对估值、FCFF DCF、股东、子公司、权威媒体、问题驱动的关系网络、风险登记表和机构评级可信度核验。`search_corpus` 不再把原始 Top-K 直接交给模型：问题先做主体、指标、期间和报表范围解析，再经多路检索、相对相关性门槛、来源覆盖选择与连续原文压缩形成 `EvidenceBundle`。发行人代码会先归一到受控语料名称；显式合并/母公司口径只接受能明确识别相同范围的片段；Q2/Q3/Q4/H2 单期值不得由累计报表直接冒充，必须交给确定性期间换算工具。索引加载同时核对原文件、元素与 chunk 内容指纹和归属关系。工具产生的证据先进入 Evidence Contract，再经指标归一写入跨运行 Fact Ledger；模型生成的是候选结论，只有 `publishable_claims` 会进入前端和最终报告。每种候选结论都必须绑定 Evidence ID；事实必须逐字引用账本并完整继承账本证据，推论/观点还必须引用账本事实并通过独立蕴含复核；复核不可用时关闭式降级。事实更正通过新记录指向旧记录，按披露日期可恢复历史信息集，绝不以最新值覆盖旧事实；披露日期未知的记录不进入历史截面。评级工具按固定顺序核查机构消歧、评级、关联主体持股、具体业务关系、评级历史、历史预测误差和假设来源；“未找到”保持为未知，且关联关系不能直接推出评级失真。关系网络工具按问题只返回相关子图，边必须包含传导机制、受影响指标、置信度、反证条件和可定位证据。DCF Skill 强制区分事实、推论与观点，并拒绝把波动率、GARCH、择时或早期预警混入估值模块。新能力优先纳入同一工具契约，而不是继续扩展独立页面。

模型按职责配置，而不是全局切换：`MODEL_DECISION` 默认 `deepseek-chat`，`MODEL_ANALYSIS` 默认 `deepseek-reasoner`，`MODEL_VERIFIER` 默认 `deepseek-chat`。旧的 `MODEL_MAIN` / `MODEL_REASON` 仍作为兼容默认值。复核模型只接收原子结论及其引用的完整事实和证据，不接收生成模型的思维过程；模型调用审计记录角色、模型、提示版本、耗时和指纹。完整规则见 [可信回答底座迭代记录](docs/iteration-log-2026-09-11-trusted-answer-foundation.md) 与 [ADR-0008](docs/adr/0008-fail-closed-trusted-answer-pipeline.md)。

`agent/` 是唯一智能体包。确定性金融公式的规范接口位于 `financial_core.calculations`，`agent.calc_tools` 仅作为现有 Agent/比赛接口的兼容适配层。持久化到结构化 `AgentResult.answer` 的数值必须调用该接口，并绑定函数名、输入、结果和 answer 路径组成的 `CalculationRef`；缺少证明或结果不一致时，`BaseAgent.run()` 自动降级为 `partial`。跨智能体数值交接由 `ValidatorAgent` 调用 `numeric_match` 核验，分别报告数值错误、币种错误和数量级错误，不让 LLM 通过自然语言自行判断“差不多相等”。

### 新增公司语料

产品按多公司研究设计，云南锗业只是一套当前可运行的样本数据。新增公司时，在 `data/corpus_registry.v1.json` 登记稳定 `entity_id`、公司名、ticker、允许的别名和研究角色；公司披露文件使用 `<公司规范名>_<期间><报告类型>.<扩展名>`，分别放入年报、季报/半年报、公告或可比公司目录，再执行 `.\dev.ps1 corpus-index` 和 `.\dev.ps1 rag-eval`。公司名、代码与别名的歧义会在注册表加载时直接报错，不能靠模型猜测合并。

当前估值快照、备忘录模板、新闻关键词、评级事实库和 Streamlit 演示数据仍有云南锗业样本适配器；它们是后续迁移对象，不应复制为第二套公司专用代码。新增公司优先通过公司注册表、受控语料索引和研究快照接口接入，待统一产物清单完成后再开放前端公司切换。

## Web 研究工作台

Web 端以“研究快照”为稳定输入接口，核心财务产物损坏时会阻止展示，估值或备忘录未生成时则局部降级。首个页签“智能体任务”用于现场演示任务、计划、工具、证据核验与运行清单；其余页签作为研究结果审阅工作台。“同口径财务比较”可在单季度、半年度与年度间切换，展示利润、CFO、Capex、投资/融资现金流、FCF、现金实现率及来源公式；累计季报只由确定性模块换算，Q4/H2 分别由 FY 减 YTD9/H1，期末现金等时点指标不参与相减。历史报告中没有成功抽取的字段会进入 `metric_gaps` 并在页面披露，按未知而不是 0 处理。“模型与预测”按参考 profile 分组展示利润表、现金流量表、资产负债表、经营表现和盈利质量，覆盖折旧摊销、营运资本变化、其他经营调整、净债务、ROCE/ROE、利润率、资产更新率、税率与偿债指标，并继续提供三情景、机械校验、证据边界和公式工作簿下载。

## 三表模型与评测

模型输入位于 data/model，确定性构建产物位于 logs/output/model_package。当前覆盖 2023A–2025A 历史期和 2026E–2028E 核心预测期；公式工作簿为适配五列模板额外延伸至 2030E。运行模型与评测单元测试可验证模型 seam、迁移能力和黄金集，evaluation.json 给出样本数、数值准确率、引用页准确率与字段覆盖率。

主工作簿为 logs/output/model_package/formula/banker_formula_workbook.xlsx。它包含 16 张审阅表、1201 条公式、可见 Checks 和逐单元格引用。当前状态严格标为 screen-grade：所有预测驱动均为集中假设，估值只将其作为交叉验证，不能据此声称决策级目标价。模型契约见 docs/model-data-dictionary.md，比赛缺口见 docs/phase5-model-readiness.md。

自主估值 v2 的核心计算不读取券商预测：它从 2021–2025 年报复算 EPS、每股净资产、毛利率、净利率、ROE 与现金转换，并结合盈利/现金流稳定性生成保守、基准和乐观情景。前端已展示 2018-02 至今的真实日度 PE(TTM) 曲线、分位及 5%/95% 缩尾算术均值；同时保留未缩尾均值供复核。由于低盈利分母会使 PE 失真，该均值是历史描述基准，不会自动冒充“合理 PE”。`data/机构盈利预测.json` 缺失时估值仍完整运行；存在时只展示独立对照。

### 风险模型评测门

`computation.ml_benchmark` 使用扩展时间窗口，每个 fold 只用当时可见数据拟合标准化参数和模型。连续目标用 Ridge 作基线，二分类目标用 L2 Logistic 作基线；XGBoost 等非线性模型通过候选适配器接入。候选模型只有在样本外主损失至少改善 5%，且无灾难性退化窗口时才允许进入风险结论。

当前云南锗业年度财报只能形成 4 个 `t → t+1` 样本，低于默认 50 样本门槛，因此 `logs/output/risk_model_benchmark.json` 明确输出 `insufficient_data` 且 `promotion.allowed=false`。下一步应建设“季度 × 可比公司”的点时面板数据，而不是在 4 个样本上调参。

FCFF DCF 由 `python -m computation.dcf` 生成 `logs/output/dcf.json`。模型逐年展示 `EBIT×(1-T)+D&A-Capex-ΔNWC`、折现因子、终值和 EV 到股权价值桥；WACC 拆出无风险利率、ERP、Beta、债务成本、税率和市场资本结构。每个输入都在 `data/dcf_assumptions.v1.json` 中声明来源、截至日期、分类和置信度。当前 Beta、标准化税率和永续增长边界仍有低置信输入，显式预测期仅三年，因此状态严格限制为 `screen-grade`。当末期 FCFF 非正时，系统不会直接套用戈登模型；只有 ROIC 能支持增长时才使用已披露的 NOPAT 再投资归一化，否则终值标记为不可用。

子公司利润页读取版本化年报披露数据并显示正负利润 Treemap、控制性质依据和补贴披露缺口；不会把子公司净利润机械加总为归母净利润。权威媒体页只消费白名单元数据缓存，可通过 `python -m tools.news_fetcher` 使用公开 RSS 元数据接口增量更新。完整口径见 `docs/iteration-pe-subsidiary-news.md`。

股东时间序列位于 `data/shareholders.v1.json`，当前覆盖 2025Q3、2025 年报及 2026Q1。分类只采用报告披露性质：国有持股展示可验证下限，香港中央结算仅作为陆股通名义持有人代理；跌出前十标记为“后续持仓未知”，不能解释为清仓。质押模块只评估压力暴露，报告未披露质押价格或平仓线时不计算爆仓概率。

关系网络数据位于 `data/research_graph.v1.json`（文件名为兼容旧入口，内容契约为 schema v2），使用版本化节点、传导边和证据引用。每条边必须声明正向/负向/双向影响、传导机制、受影响指标、置信度、投资推论、可观测指标、反证条件及至少一个证据 ID；页面既提供问题相关的交互子图，也提供不依赖颜色和悬浮操作的表格降级。券商免责声明只标记为一般来源风险，不能据此断言券商与标的存在具体利益冲突。

“结论证据”页通过统一 `Claim` 接口核对核心产业链结论：PDF 引用必须给出真实页码并按需渲染原页，Markdown 引用必须命中真实章节标题；无法精确命中时只标注文件级定位，绝不生成伪摘录。维护图谱时应先把材料放入受控 `data/` 语料，再补证据引用，最后运行 `.\dev.ps1 quality` 验证路径、页码、章节和界面契约。

Windows 用户也可双击 `start_web.bat`；脚本优先使用 `.venv`，找不到 Python 时会给出明确安装提示。

## 依赖升级

```powershell
.\scripts\setup.ps1 -UpgradeLocks
.\dev.ps1 quality
```

`requirements.in` / `requirements-dev.in` 是直接依赖升级源，`requirements.lock` / `requirements-dev.lock` 是安装权威。不要手工只改某个锁文件。联网依赖漏洞审计使用 `.\.venv\Scripts\python -m pip_audit -r requirements.lock --disable-pip --no-deps --progress-spinner off`；CI 会独立执行该步骤，日常质量门不依赖网络。

技术决定记录在 [ADR-0001](docs/adr/0001-python-runtime-and-locks.md)、[ADR-0002](docs/adr/0002-company-fundamentals-valuation.md)、[ADR-0003](docs/adr/0003-formula-first-three-statement-model.md)、[ADR-0004](docs/adr/0004-bounded-research-agent.md)、[ADR-0005](docs/adr/0005-separate-controlled-rag-from-evaluation.md)、[ADR-0006](docs/adr/0006-structured-rating-facts-and-fixed-workflow.md)、[ADR-0007](docs/adr/0007-document-package-before-retrieval.md)、[ADR-0008](docs/adr/0008-fail-closed-trusted-answer-pipeline.md) 与 [ADR-0009](docs/adr/0009-extractive-evidence-compilation-and-temporal-facts.md)。第三方使用范围见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 架构判断

当前不建议用 Java 重写后端。项目的主要依赖与风险集中在 Python 的 PDF/数据处理生态、确定性计算以及 Streamlit 演示链；Java 迁移会引入双语言数据契约、部署和回归成本，且不能解决当前前端耦合与产物校验问题。若未来出现明确的高并发服务化需求、组织已有成熟 Java 平台，或 Python 运行性能经基准测试成为瓶颈，再以稳定的研究快照接口作为迁移 seam 评估局部服务化。

## 尚未完成

- 当前 `Claim` 契约覆盖核心产业链投资推论；备忘录中的全部自由叙事尚未逐句结构化，不能宣称所有段落都已结论级定位。
- 公司身份、RAG 检索与任务规划已经配置化，但估值输入、备忘录模板、新闻、评级和部分 Web 展示仍绑定首个样本；在这些产物完成统一的 `issuer_id/run_id/as_of` 清单前，不能宣称端到端多公司切换已经完成。
- 图谱数据目前由研究者维护并经契约校验；后续可在不改变 v2 展示接口的前提下接入“候选边自动抽取 → 人工复核 → 发布”的流水线。
- PDF 证据按需渲染精确原页，尚未提供浏览器原生 PDF 阅读器中的页内高亮。
- 评级事实库目前只覆盖东吴证券对云南锗业的一份研报及现有披露边界；持股、具体投行业务和历史预测误差仍是明确证据缺口，不能据此给出“可信/不可信”的二元结论。
- 基本面 Golden Set 首版只有 3 个意图、9 种问法；仍需扩展到附注、分部、跨公司/跨期、股东风险、报告纠错、更多机构评级和 OCR 噪声场景，当前覆盖率不能外推为未知问题准确率。
- 10 张既有图片通过与原图哈希绑定、人工复核的 `.ocr.txt` sidecar 进入检索；这解决了当前固定图片集的证据可达性，但不是可泛化的自动 OCR 引擎。新增图片必须先生成并人工复核 sidecar，否则继续明确标记为待 OCR。
- 本地轻量语义检索候选已在 63 个问题的回归集上对比，Recall@5、MRR 和改写一致性均低于现有基线，因此未启用。该集合不是独立留出集；后续若评估神经向量模型，应另留盲测样本并通过相同晋级门，不能因“用了 embedding”就默认更好。
