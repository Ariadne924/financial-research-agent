# 文献综述与工程痛点对照

供竞赛报告"相关工作"及"系统设计动机"部分使用。引用信息已尽量核实完整作者，标注"待核实"的条目请在正式写入报告前自行确认作者与出版信息。

---

## 一、金融场景下的LLM幻觉问题

### 核心文献

**Zhang, M., Fu, J., Warrier, T., Wang, Y., Tan, T., & Huang, K. (2025).**
*FAITH: A Framework for Assessing Intrinsic Tabular Hallucinations in Finance.*
Proceedings of the 6th ACM International Conference on AI in Finance (ICAIF), pp. 159–167.
arXiv:2508.05201

**核心发现：**（这个问题我们只能用工程化的手段解决，所以我们的技术是什么）
- 提出四档金融推理复杂度分类：直接查表(Direct Lookup)、比较计算(Comparative)、双变量计算(Bivariate)、多变量计算(Multivariate)，推理复杂度越高，模型幻觉率越高，部分模型在多变量档位准确率接近0%
- 数量级/单位错误（scale error）是被低估的错误来源，单独修正这一类错误可使Llama-3.3-70B准确率从37%提升至57.7%
- 案例分析显示模型在多步推理中存在"证据遗漏型"错误：本该联动使用的关联数据表未被引用，仅用局部数据得出看似合理但错误的结论
- 论文性质为**评估框架**，未提出系统性缓解方法，作者在结论中明确指出这是"迈向缓解的第一步"

**在报告中的定位建议**：作为"为什么需要证据核验机制"的立论依据，引用其"证据遗漏型幻觉"的案例分析来说明我们设计`required_evidence`/`evidence_used`核验机制的动机。不要引用为"该论文提出了解决方案"。

---

## 二、结构化通信协议与多智能体协调

### 核心文献（待核实完整引用信息）

- **《Coordination Primacy Hypothesis》相关论文**（2026）：提出智能体间协调协议设计质量对系统表现的影响可能大于模型规模本身，但作者本人也指出该假说尚缺乏完善的评测体系去验证。
- **多智能体金融系统综述**（2026）：指出目前LLM驱动的交易/投研系统中，智能体间通信普遍依赖非结构化自由文本，容易引入歧义、阻碍推理一致性；同时指出学界目前缺乏统一的agent架构标准，不确定性量化(uncertainty quantification)仍是开放问题。

**在报告中的定位建议**：作为"为什么我们选择结构化schema而非自然语言做agent间通信"的设计动机。这两篇具体的作者、发表venue需要你自己重新检索确认后再写入正式引用，避免二手转述出错。

### 工程实现参考

**Anthropic Structured Outputs**（Claude Developer Platform，2026年2月GA）
通过约束解码保证API响应严格匹配JSON Schema/工具定义，官方文档明确将"多智能体架构中智能体间通信的一致性与稳定性"列为核心应用场景之一。

**DeepSeek Function Calling strict模式**（DeepSeek API文档）
同样通过服务端schema校验保证工具调用参数严格符合定义，是我们在国产模型约束下采用的对应方案。

---

## 三、工具路由与"换问法失败"问题

### 核心文献

**GRETEL: A Goal-driven Retrieval and Execution-based Trial Framework for LLM Tool Selection Enhancing.**
arXiv:2510.17843

**核心发现：** 提出"语义-功能鸿沟"(semantic-functional gap)概念——工具检索普遍依赖语义相似度匹配，但语义相关不等于功能可用，存在参数不匹配、权限缺失、语义混淆等失效模式；主张用沙盒执行验证替代纯语义匹配。

**PlanBench-XL: Evaluating Long-Horizon Planning of LLM Tool-Use Agents in Large-Scale Tool Ecosystems.**
arXiv:2606.22388

**核心发现：** 在包含1665个工具的1665个真实场景基准上测试，顶尖模型（GPT-5.4）在工具链正常时达到51.90%准确率，但在引入工具失败/缺失的"阻断"场景下，准确率骤降至11.36%。该论文进一步指出，当失败缺乏明确错误信号，或恢复需要更长的替代路径时，agent尤其脆弱。

**在报告中的定位建议**：PlanBench-XL的数据可直接作为"工具失败自动降级机制为何是硬性需求而非锦上添花"的实证支撑。GRETEL的"语义-功能鸿沟"概念可用来解释项目最初遇到的"预设问题能跑、换一种问法就失败"这一现象的理论成因。

---

## 四、自我纠错与Validator闭环设计

### 核心文献

**Madaan, A., et al. (2023).** *Self-Refine: Iterative Refinement with Self-Feedback.* arXiv:2303.17651

**核心发现：** 提出LLM通过生成初始输出、自我反馈、迭代修正的闭环模式，是该方向的奠基性工作。

**CorrectBench 相关论文**（Can LLMs Correct Themselves? A Benchmark of Self-Correction in LLMs, 2025）

**核心发现：** 将自我纠错方法归纳为三类：
- **S1 内在纠错**：仅依赖模型自身能力发现和修正错误（如Self-Refine、CoVe、Reflexion-v1）
- **S2 外部纠错**：借助搜索引擎、代码执行器等外部资源（如CRITIC、Reflexion-v2）
- **S3 微调纠错**：通过针对性微调增强纠错能力

**在报告中的定位建议**：这个分类对我们的方案定位很重要——我们的validator闭环依赖`calc_tools`确定性计算和`numeric_match`数值核验等外部工具，属于**S2外部纠错**范畴，而非单纯依赖模型自我反思的S1方案。报告中应明确这一定位，因为S2类方法在可靠性上通常优于纯S1方案，这是一个值得强调的设计选择而非事后包装。

---

## 五、金融领域评测基准构建方法论

### 核心文献

**Golden Touchstone: A Comprehensive Bilingual Benchmark for Evaluating Financial Large Language Models.**
EMNLP 2025 Findings, pp. 22544–22560. arXiv:2411.06272
开源代码：https://github.com/IDEA-FinAI/Golden-Touchstone

**核心发现：** 首个覆盖中英双语的金融LLM综合评测基准，涵盖8类核心金融NLP任务，针对现有金融benchmark普遍存在的语言覆盖有限、数据质量不高、评测协议不完善等问题提出系统性解决方案。

**FinToolBench: Evaluating LLM Agents for Real-World Financial Tool Use.**
arXiv:2603.08262

**核心发现：** 构建760个真实金融工具与295道需要工具调用的问题（166单工具、129多工具），标注时效性、意图类型、监管域等金融专属属性；提出用LLM作为评委打分存在跨批次不稳定的问题，主张能用确定性规则评分的场景应尽量避免依赖LLM判断。

**在报告中的定位建议**：这两篇是"评测单一模型能力"的benchmark，与我们"评测端到端多智能体系统表现"的Golden Set在评测对象上不同，报告中引用时需明确这一区别，避免被认为混淆概念。可参考其数据集构建流程（工具收集→可执行性过滤→人工质检等分阶段方法）作为我们自己Golden Set构建方法论的参考框架，而非直接套用其评测任务本身。

---

## 六、痛点与设计对策总览表

| 痛点 | 文献支撑 | 我们的设计对策 |
|---|---|---|
| 模型偷懒，忽略本该联动使用的关联数据 | FAITH（证据遗漏型幻觉案例） | `BaseAgent.run()`中的证据覆盖率自动核验（声明所需证据 vs 实际引用证据） |
| 数量级/单位错误 | FAITH（scale error统计） | 校验智能体单独设置"量级核验"关卡 |
| 智能体间自然语言通信引入歧义 | 多智能体协调综述（待核实） | 用`AgentTask`/`AgentResult`结构化schema替代自由文本传递 |
| 自然语言→结构化任务翻译不稳定 | （工程问题，非直接文献支撑） | DeepSeek Function Calling strict模式，保证格式层100%合规 |
| 换一种问法，工具路由失败 | GRETEL（语义-功能鸿沟） | 路由正确率单独作为评测指标，不与格式层成功率混为一谈 |
| 工具调用失败无降级处理 | PlanBench-XL（阻断场景准确率骤降数据） | 自动换参数重试→补充证据来源→明确说明缺口的三级降级策略 |
| Validator只能通过/不通过，无法反馈修正 | Self-Refine、CorrectBench（S2外部纠错分类） | evaluator-optimizer闭环，最多两轮自动修正，超限转人工复核 |
| 系统性能测试仅证明"没崩溃"，未证明"结果可靠" | FinToolBench（LLM评委跨批次不稳定问题） | 构建含标准答案、容许误差、来源页码的Golden Set，能用确定性规则评分的场景不依赖LLM判断 |
| LLM输出即使temperature=0仍存在非确定性 | （多篇文献提及，具体待核实） | 离线确定性演示模式 + 数值计算全部代码化（calc_tools），不依赖LLM心算 |

---

## 写作提示

1. 表格里"待核实"的文献，正式写入报告前请自行到arXiv或对应会议官网核实完整作者列表和出版信息，不要直接照抄本文档的转述内容
2. FAITH论文的定位务必写清楚——它是评估框架论文，不是解决方案论文，避免被答辩老师抓到"过度解读文献结论"
3. Golden Touchstone和FinToolBench是评测单一模型的benchmark，与你们的端到端系统评测在评测对象上不同，报告里需要明确这个区分，体现你们对评测方法论边界的清晰认识，而不是简单堆砌引用

