# 《Buy-side Investment Research Agent：研究筛选、Gap Analysis 与工程路线图》

> 联网核验截止:2026-09-10。凡未能核实之处,明确标注"未核实",不做推断。
> 说明:本报告未能定位到你描述的"原报告"原文(含 `RatingCredibilityAssessment`、`conflict_strength_score`、卖方评级可信度主 workflow 等具体设计),因此本报告不是"逐条批判某份具体原文",而是**从零构建**你要求的完整 Buy-side Investment Research Agent 设计,并在第十九节把"这类金融 RAG+Multi-Agent+卖方可信度报告"常见的可疑论断模式作为一份**通用审查清单**列出——供你对照检查自己手上的任何版本。这一处理方式本身就是本报告要教给你的方法论:**没有证据支撑的东西,不装作看到了。**

---

## 目录

1. Executive Conclusion
2. What a Real Buy-side Research System Actually Does
3. Buy-side Workflow Coverage Matrix
4. Current Architecture Diagnosis(针对"金融 RAG+Multi-Agent"这一类报告的通病)
5. Critical Missing Capabilities
6. InvestmentCase Ontology
7. Point-in-Time Data Architecture
8. Evidence / Fact Versioning
9. Expectations & Consensus Architecture
10. Variant Perception
11. Thesis / Catalyst / Risk Architecture
12. Financial Modeling Layer
13. Market-Implied Expectations / Reverse DCF
14. Source Credibility Module Repositioning
15. Entity Master
16. Agent / Workflow Architecture
17. Validator Hierarchy
18. Evaluation & Golden Set
19. Questionable / Weak / Low-ROI Claims(通用审查清单)
20. Technology Screening
21. Benchmark Gates
22. Reject / Deprioritize List
23. Final Recommended Technology Stack
24. P0 / P1 / P2 Roadmap
25. Two-week Execution Plan
26. Researcher Capability Gap
27. Recommended Reading
28. Final Buy-side Research Architecture
29. Final Five Questions

---

## 一、Executive Conclusion

1. **系统的核心资产不应该是"读了多少资料、调了多少 Agent",而应该是一条可追溯、point-in-time 正确、可版本化的链条**:Evidence → Fact → Operating Driver → Financial Forecast → Consensus/Market Expectation → Variant Perception → Thesis → Catalyst/Kill Condition → Valuation → Investment Action → Monitoring。如果这条链没有被显式建模成数据结构,那么无论 Agent 数量多少、RAG 多先进,系统本质上仍是"一个会查资料的聊天机器人",不是研究平台。
2. **金融数字的计算权必须从 LLM 手里拿走**,这不是本报告的观点,是横跨本次调研全部证据(从 FAITH 的多变量计算准确率骤降到接近 0%,到本报告自己核验的多个生产级 RAG 项目的设计取向)反复出现的唯一无争议结论。LLM 的角色应严格限定在:信息抽取、假设生成、证据综合、矛盾检测、自然语言解释——不包括增长率、利润率、EPS、FCF、WACC、DCF、乘数、敏感性分析等任何确定性计算。
3. **Point-in-Time 是这次返工中最容易被低估、但一旦缺失会让所有回测和历史复盘结论直接失效的一层**。如果系统不能保证"在历史时点 T 做出的结论只使用 T 当时已可得的信息",那么任何"这个方法论在历史数据上验证有效"的说法都不可信——这不是锦上添花的功能,是整个系统可信度的地基。
4. **Expectations / Variant Perception 是本报告认定的、原有技术栈里最大的业务空白**。买方研究真正区别于"财报总结"的地方,不是"看得懂三张表",而是"知道市场信什么、我们信什么、差在哪个 driver、这个差异值多少钱"。这套能力目前在你之前调研的任何论文/项目中都找不到现成实现,必须自己设计。
5. **技术选型的结论是:GraphRAG(微软官方版)应从候选清单中移除**——本次核验确认其官方仓库明确处于 maintenance mode,不再接受新功能与新 PR(见第二十节,附核验时间戳)。**RAGFlow、LightRAG、Splink 三者本次核验均为活跃维护、有真实生产使用场景**,可以进入 Benchmark/AB Test 候选,但**不能不经自己的 benchmark 直接接入**。Neo4j、LangGraph 是否需要,取决于关系复杂度和状态机复杂度是否真的超出 SQL/Pydantic 能优雅处理的范围——本报告的结论是:**在项目当前阶段,大概率不需要**。
6. **允许最终架构比"GraphRAG+Neo4j+LangGraph+Multi-Agent"简单得多**。本报告最终推荐的技术栈核心是:结构化关系数据库(存 InvestmentCase 全部状态)+ 确定性金融计算引擎(纯 Python,不经过 LLM)+ 混合检索(向量+关键词,元数据强约束)+ 显式状态机(不依赖某个特定 Agent 框架)+ Pydantic 定义的强类型 Investment State。复杂度应该花在"业务逻辑的正确性"上,不应该花在"用了多先进的框架"上。

---

## 二、What a Real Buy-side Research System Actually Does

买方股权研究的完整工作流(本报告用作后续一切评价的标尺):

```
1. Idea Generation / Triage
   └ 为什么现在研究?为什么可能 mispriced?什么信息能最快证伪这个 idea?

2. Business & Industry Understanding
   └ business model → segment economics → industry structure → competitive advantage
   └ 关系(供应商/客户/竞争对手)必须落到 operating mechanism → financial impact,
     "知道谁是谁的供应商"本身不是研究成果

3. Evidence Collection
   └ 一手/二手/推导来源必须分层标注,不能混为一谈

4. Financial Model
   └ raw filing → normalized financials → operating drivers → forecast →
     三张报表 → EPS/FCF/ROIC → valuation

5. Expectations(必须五分)
   └ Historical Actual / Management Guidance / Sell-side Consensus /
     Internal Estimate / Market-Implied Expectation

6. Variant Perception
   └ 市场信什么?consensus 信什么?我们信什么?差异在哪个 driver?值多少钱?

7. Valuation
   └ DCF / relative / SOTP / reverse DCF / implied expectations / scenario

8. Catalyst
   └ 即使判断正确,什么事件会让市场认识到?

9. Risk / Anti-thesis
   └ thesis risk / model risk / event risk / data risk,
     必须包含 disconfirming evidence 与 kill condition,不是风险列表

10. Portfolio Implication
    └ expected return / probability-weighted payoff / position sizing / add-trim-exit

11. Monitoring / Thesis Update
    └ 新信息 → FACTUAL_UPDATE_ONLY / ESTIMATE_CHANGING / THESIS_STRENGTHENING /
      THESIS_WEAKENING / THESIS_INVALIDATING / POSITION_ACTION_REQUIRED / IRRELEVANT
```

**这条链的本质**:前半段(1-4)是"了解发生了什么",中段(5-9)是"了解与市场的分歧、以及分歧成立/证伪的条件",后半段(10-11)是"把分歧转化为可执行的仓位决策,并持续检验它是否还成立"。**绝大多数"金融 RAG+Agent" 项目只做到第 3-4 步就停了**,把"生成一篇像研报的文章"当作终点——这正是本报告要纠正的根本方向性错误。

---

## 三、Buy-side Workflow Coverage Matrix

下表评估的是"典型的金融 RAG+Multi-Agent+术语归一化+知识图谱"这一类项目(涵盖你此前调研涉及的技术方向)相对上述 11 步真实 workflow 的覆盖情况,而非某份具体原文:

| Workflow | 典型覆盖 | Coverage Level | Business Value | 现存问题 | 需要重建的内容 | Priority |
|---|---|---|---|---|---|---|
| 1. Idea Generation / Triage | 几乎不存在 | Missing | 高 | 大多数系统从"已选定公司"开始,没有 screen/theme/mispricing 来源的建模 | 需要显式的 Idea 对象:触发来源、初步 mispricing 假说、"最快证伪信息"清单 | P1 |
| 2. Business & Industry Understanding | RAG+知识图谱可覆盖检索层面 | Partially Covered | 中高 | 知识图谱多止步于"实体关系存在",没有连到 operating mechanism → financial impact | 需要把关系抽取的输出字段扩展为"关系类型+对财务科目的传导路径" | P1 |
| 3. Evidence Collection | RAG/分块/检索是本类项目最成熟部分 | Fully Covered(检索层)/ Partially Covered(来源分层) | 高 | 一手/二手/推导来源常常不加区分地混在同一证据库里 | EvidenceRef 必须携带 source_type 字段(见第七节) | P0 |
| 4. Financial Model | 通常被"数值抽取"替代 | Mis-positioned | 高 | 把"从表格里抠出一个数字"当成"财务建模",没有 driver-based forecast | 需要独立的确定性财务建模层(见第十二节) | P0 |
| 5. Expectations(五分) | 几乎不存在 | Missing | 极高 | 通常只有一个模糊的"forecast"字段,不区分五类来源 | ExpectationsBook(见第九节) | P0 |
| 6. Variant Perception | 完全空白 | Missing | 极高 | 本次调研(含此前文献综述)未找到任何现成方法论实现 | VariantPerception Object(见第十节) | P0 |
| 7. Valuation | 通常缺失或只有简单乘数 | Missing / Partially Covered | 高 | reverse DCF、implied expectations 几乎不存在 | 见第十三节 | P1 |
| 8. Catalyst | 完全空白 | Missing | 高 | 没有把"什么事件让市场认识到"结构化 | CatalystBook(见第十一节) | P0 |
| 9. Risk / Anti-thesis | 通常退化为风险列表 | Technically Present but Low Business Value | 高 | 生成一堆"风险因子"文本,没有 kill condition、没有 disconfirming evidence 追踪 | RiskRegister(见第十一节) | P0 |
| 10. Portfolio Implication | 几乎不存在 | Missing | 中高(取决于项目范围) | 大多数系统止步于"目标价",没有 probability-weighted payoff、position sizing | DecisionState(见第六节) | P1 |
| 11. Monitoring / Thesis Update | 通常不存在,新信息进来就重新生成整篇报告 | Missing | 极高 | 缺少状态机式的"这条新信息意味着什么"判断 | MonitoringState + 状态转移规则(见第十一节) | P0 |
| (辅助)卖方评级可信度/利益冲突 | 常常被过度投入,篇幅甚至超过核心 workflow | Mis-positioned | 中(仅作为 Source QC,不该是主线) | 见第十四节详细重定位 | 降级为 EvidenceLedger 下的 Source Quality 子模块 | P1 |
| (辅助)RAG / GraphRAG / Entity Resolution / Agent Orchestration | 通常是技术投入最集中的地方 | Technically Present but not sufficient alone | 中(是 infrastructure,不是目标本身) | 把"用了先进技术"等同于"系统更好",忽视了它们只是 execution/retrieval/relationship 层 | 保留,但明确降级为支撑层而非核心 ontology(见第一节原则) | 视 benchmark 结果 |

**核心诊断**:第 5、6、8、9、11 五个 workflow 环节是**结构性空白**,恰好是买方研究"区别于普通财报总结"的核心环节。如果项目的技术投入继续集中在第 3 项(证据收集/RAG)和辅助项(卖方可信度、知识图谱),而不填补 5/6/8/9/11,那么无论技术多精致,产出物在业务性质上仍然是"智能文档总结工具",不是"投研系统"。

---

## 四、Current Architecture Diagnosis(通病诊断)

把"辅助问题当成主问题"的典型症状(对照检查你自己项目是否存在):

1. **把 Source QC 当成核心 Ontology 的最高层对象**。如果系统的顶层数据结构是 `RatingCredibilityAssessment` 或任何"评估卖方报告可信度"的对象,这意味着系统在回答"这份证据我该信多少",而不是"这家公司该不该买"——前者应该是后者的一个输入权重,而不是系统本身的产出物。
2. **把"抽取到的事实"当成研究的终点**,而不是"支持或反对某个 thesis 的证据"。Fact 表如果没有 `affects_thesis_id`、`supports/weakens/invalidates` 这类字段挂钩到 Thesis 对象,那么系统本质上是一个"结构化的资料库",而不是"研究状态机"。
3. **给主观判断赋精确数值但没有 calibration**。任何形如"利益冲突强度 0.72"的输出,如果背后没有监督标签、没有历史结果校准、没有 out-of-sample 验证,这个数字的精度是虚假的——它会让使用者产生"系统很严谨"的错觉,但实际上跟"高/中/低"三档定性判断的信息量没有本质差别,却因为看起来精确而更容易被误用。
4. **"未查到"被处理成"不存在"**。持股信息/关联关系信息如果因为爬虫没抓到、接口没覆盖、文档没解析出来就被判定为 False,这是系统性偏差来源——会让系统对"信息不透明的可疑主体"给出错误的"干净"结论,而这恰恰是风险最高的情形。
5. **技术选型顺序颠倒**:先决定"要用 GraphRAG/Neo4j/LangGraph/Multi-Agent",再去找能证明这些技术有用的业务场景,而不是先定义业务需要什么能力,再倒推需要什么技术。本报告第二十节的所有技术评估都严格遵循"先问业务问题,再看技术能否回答"的顺序。
6. **把"能生成一篇看起来专业的研报"当成验收标准**。这是一个特别危险的错觉,因为 LLM 天生擅长生成"读起来像专业分析"的文本,而这与"分析本身是否正确、是否 point-in-time 一致、是否可追溯"完全是两件事。Golden Set 的设计(第十八节)必须专门防范这一点。

---

## 五、Critical Missing Capabilities

按业务影响排序(不是按实现难度排序):

1. **Point-in-Time 正确性**——没有它,任何历史验证都不可信(第七节)
2. **Expectations 五分类的显式建模**——没有它,"预期差"这个买方研究的核心概念无从谈起(第九节)
3. **Variant Perception 的结构化表达**——没有它,系统只能"总结市场已经知道的信息",无法产生差异化判断(第十节)
4. **Thesis 作为可版本化对象、而非一次性文本**——没有它,新信息进来只能重新生成一整篇报告,无法做"这条新闻是否改变了我的判断"这种增量推理(第十一节)
5. **确定性金融计算引擎与 LLM 的严格边界**——没有它,任何数字都有被 LLM 静默算错的风险,且无法追溯(第十二节)
6. **Kill Condition / Disconfirming Evidence 的主动追踪**——没有它,thesis 只会被"确认偏差"式地不断强化,永远不会被主动证伪

---

## 六、InvestmentCase Ontology

顶层对象重新设计如下,`RatingCredibilityAssessment` 不作为顶层对象,而是挂在 `EvidenceLedger` 之下:

```
InvestmentCase
├── SecurityMaster          # 标的身份:证券代码、上市地、股本结构、point-in-time 有效区间
├── EntityMaster             # 法律主体关系(见第十五节),与 SecurityMaster 分离
├── EvidenceLedger           # 所有原始证据,point-in-time versioned(见第七节)
│   └── SourceCredibility    # 卖方研报/新闻等来源的质量评估——Source QC,不是投资结论
├── FactStore                # 从 Evidence 抽取的结构化事实,FactVersion 化(见第八节)
├── OperatingDriverModel     # 收入/成本/资本结构的驱动因子树(见第十节 Revenue 拆解示例)
├── FinancialModel           # 确定性计算得到的历史标准化财务与预测(见第十二节)
├── ExpectationsBook         # Actual/Guidance/Consensus/Internal/Market-Implied 五分类(第九节)
├── VariantPerceptions       # 差异对象列表,每个挂在具体 driver 上(第十节)
├── ThesisRegister           # Thesis 对象的集合,带版本与状态机(第十一节)
├── CatalystBook             # 催化剂列表,带时间窗口与验证状态
├── ScenarioBook             # 情景假设与对应的估值输出(确定性计算)
├── RiskRegister             # 风险登记,含 kill_condition / disconfirming_evidence
├── DecisionState            # 当前仓位建议:方向、confidence、expected payoff、position sizing
├── PositionState            # 实际持仓状态(如适用):add/trim/exit 条件是否触发
└── MonitoringState          # 新证据进入后的状态转移记录(第十一节)
```

**字段职责表**(节选,完整版随各节展开):

| Object | 关键字段 | Deterministic 还是 LLM 产生 | 是否需要 EvidenceRef | 是否需要 PIT 版本化 |
|---|---|---|---|---|
| FactStore | value, unit, currency, fiscal_period | LLM 抽取 + 确定性校验(单位/量纲) | 必须 | 必须 |
| FinancialModel | growth, margin, EPS, FCF, WACC, DCF output | **完全确定性**,LLM 不得参与计算 | 每个 driver 假设需要 | 必须(fiscal_period + as_of) |
| ExpectationsBook | 五类预期值 | Consensus/Actual 来自数据源;Internal 来自分析师/Agent 假设 | 必须 | 必须 |
| VariantPerceptions | delta, mechanism, driver_path | LLM 生成 mechanism 解释,数值 delta 确定性计算 | 必须 | as_of 必须 |
| ThesisRegister | claim, confidence, status | LLM 生成 claim/mechanism,状态转移由规则引擎判定 | supporting/contradicting evidence 必须 | version 必须 |
| CatalystBook | event_type, expected_window, materialized | LLM 识别候选,人工/规则确认 | 必须 | as_of 必须 |
| RiskRegister | kill_condition, disconfirming_evidence, probability | LLM 生成候选,不自动赋概率(除非有 calibration) | 必须 | version 必须 |

---

## 七、Point-in-Time Data Architecture

**核心问题**:如何保证时点 T 的结论只使用 T 时刻已经可得的信息。

### 7.1 时间字段体系

必须区分以下字段,不能合并:

```
fiscal_period       # 该数据经济上归属的会计期间(如 2026Q1)
reported_period      # 财报口径的期间标签(可能与 fiscal_period 一致或有滞后差异)
period_start / period_end   # 期间的起止日期

published_at         # 数据/文件被公开发布的时间
available_at          # 数据对系统/研究员实际可获得的时间(可能晚于 published_at,
                       # 例如需要人工/系统解析延迟)
effective_at          # 该数据在业务上生效的时间(如新会计准则生效日)

retrieved_at          # 系统实际抓取到该数据的时间
ingested_at           # 数据进入系统存储的时间
extracted_at          # LLM/解析器从原始文档中抽取出结构化值的时间
```

**示例**(与你给出的完全一致,直接采纳):2026Q1 财务数据经济上属于 `fiscal_period=2026Q1`,但 `published_at` 可能是 `2026-04-28`。任何 `decision_at < published_at` 的查询,**必须不能访问该数据**。这条规则应实现为查询层的硬性过滤,而不是依赖 Agent"记得"不要用未来数据。

### 7.2 已验证的行业参照(点到为止,未逐一深入核实每家的技术细节,标注为方向参考)

FactSet Point-in-Time Consensus、S&P Point-in-Time fundamentals、LSEG/Refinitiv PIT 数据体系、ALFRED(Archival FRED,美联储圣路易斯分行维护的宏观数据"发布版本历史"库)、SEC EDGAR 的 filing acceptance timestamp,都是"金融数据必须记录发布版本历史"这一原则在真实机构级数据体系中的具体实现范式。**本报告未对这些商业数据源的具体 API/schema 做逐一联网核验**(不在项目当前可获取的数据范围内),仅作为设计参照方向:核心可借鉴原则是"每个数值不是一个单一值,而是一条版本历史,查询时必须显式声明'as of when'"。

### 7.3 Bitemporal 概念

采用数据库文献中的经典 bitemporal 模型,区分:
- **Valid Time**(业务上何时成立,对应 `fiscal_period`/`effective_at`)
- **Transaction/Knowledge Time**(系统何时知道这件事,对应 `ingested_at`/`retrieved_at`)

这两条时间轴独立存在,是实现"历史时点回放不泄漏未来信息"的数据库理论基础。

### 7.4 EvidenceRef V2(重构)

```python
class EvidenceRefV2(BaseModel):
    evidence_id: str
    source_document_id: str
    source_version_id: str          # 同一文件可能有多个版本(更正稿/补充公告)
    source_type: Literal["primary", "secondary", "derived"]  # 原始/转述/推导
    source_provider: str             # 交易所/公司IR/数据供应商/卖方等

    fiscal_period: str
    period_end: date

    published_at: datetime
    available_at: datetime
    effective_at: Optional[datetime]

    retrieved_at: datetime
    ingested_at: datetime
    extracted_at: datetime

    page: Optional[int]
    section: Optional[str]
    span_start: Optional[int]
    span_end: Optional[int]

    text_snippet: str
    content_hash: str

    parser: str
    parser_version: str
    extraction_method: Literal["rule", "llm", "hybrid"]
    model_version: Optional[str]

    revision_type: Literal["initial", "correction", "restatement", "preliminary_to_final"]
    supersedes_version_id: Optional[str]

    point_in_time_eligible: bool     # 是否可用于历史时点回放(有的数据源无法追溯 available_at,应显式标记不可用)
```

对照你此前"只有 document/page/hash/extracted_at"的问题诊断:确实不足——缺失了 `available_at` 这个 PIT 查询的核心字段、缺失 `source_type` 导致一手/二手/推导来源被混为一谈、缺失 `revision_type`/`supersedes_version_id` 导致财报更正/重述无法正确处理、缺失 `point_in_time_eligible` 导致系统无法主动声明"这条数据不能用于历史回放"。

### 7.5 FactVersion(禁止覆盖历史值)

```python
class FactVersion(BaseModel):
    fact_id: str
    version_id: str

    entity_id: str
    metric_id: str                   # 指向指标本体(见此前文献综述 RQ5)

    value: Decimal
    unit: str
    currency: str
    scale: str                       # 万元/亿元/原始值,必须显式而非隐含

    valid_from: date                 # 业务上何时开始成立
    valid_to: Optional[date]

    known_from: datetime             # 系统何时开始知道这个版本(knowledge time)
    known_to: Optional[datetime]

    published_at: datetime
    available_at: datetime

    source_version: str              # 指向 EvidenceRefV2.source_version_id

    preliminary: bool
    restated: bool
    corrected: bool

    supersedes: Optional[str]        # 指向被取代的 version_id
```

**PIT 查询逻辑**(伪代码):
```python
def get_fact_as_of(entity_id, metric_id, decision_at: datetime):
    candidates = FactVersion.query(entity_id=entity_id, metric_id=metric_id)
    valid = [f for f in candidates if f.available_at <= decision_at]
    if not valid:
        return None  # 显式返回"该时点尚不可得",不得静默回退到最新值
    return max(valid, key=lambda f: f.available_at)
```

这条查询逻辑应该是系统里**唯一**允许获取历史财务数据的入口,任何绕过它直接查最新值的路径都是 look-ahead bias 的潜在来源。

---

## 八、Evidence / Fact Versioning

补充第七节未尽事项:

- **修正/重述的处理**:一条 `restated=True` 的 FactVersion 不应删除或覆盖原始 `preliminary=True` 的版本,而是通过 `supersedes` 链接,保留两者。历史时点 T 若早于重述发布,查询应仍返回 preliminary 版本——这正是"历史上那个时点的分析师看到的数字",即使后来被证明不准确,这也是当时决策的真实依据。
- **Consensus 快照的版本化**:Consensus 数值本身会逐日变化(见第九节),每一次快照都应作为独立的 FactVersion 处理,而不是用一个"当前值"字段覆盖式更新。
- **Stale-data 检测**:当查询某个 `metric_id` 在 `decision_at` 时点的最新可得值,如果该值的 `available_at` 与 `decision_at` 之间间隔超过合理阈值(如季度指标超过 100 天未更新),系统应主动标注 `stale=True`,而不是安静地返回一个可能已经过时的数字。

---

## 九、Expectations & Consensus Architecture

### 9.1 理论依据

联网核验确认(哥伦比亚商学院出版社官方页面):Mauboussin 与 Rappaport 在《Expectations Investing》中提出的核心方法论是,不再从零预测现金流,而是"以已知量——股价——为起点,反推该价格隐含了怎样的未来财务表现预期",再评估这些预期被修正的可能性,他们称此为"expectations infrastructure"框架,追踪从销售、成本、投资等基本经济驱动力到价值驱动因子的传导路径(cite index="144-1">rather than forecasting cash flows, investors should begin by estimating the expectations embedded in a company's stock price, then assess the likelihood of expectations revisions, using an "expectations infrastructure" framework that traces value creation from basic economic forces to value drivers</cite)。Variant Perception 被 Mauboussin 本人明确定义为"持有一个关于公司财务前景的、有充分依据但尚未被股价反映的观点"(cite index="141-1">variant perception is holding a well-founded view about a company's financial prospects that are not priced into the stock, in other words, your expectations and the expectations implied by the market differ</cite)。这两句定义应直接作为项目 `VariantPerception` 对象设计的第一性依据。

### 9.2 ExpectationsBook Schema

```python
class ExpectationEntry(BaseModel):
    metric: str                      # 指向指标本体
    driver: Optional[str]            # 如适用,指向具体 driver(见第十节)
    fiscal_period: str

    expectation_type: Literal[
        "historical_actual",
        "management_guidance",
        "sellside_consensus",
        "internal_estimate",
        "market_implied",
    ]

    value: Decimal
    unit: str
    currency: str

    as_of: datetime                  # 该预期值成立的时点(consensus 每日在变)
    available_at: datetime

    source: str
    evidence: List[str]              # EvidenceRefV2.evidence_id 列表
    version: str
```

五类严格分表存储,**不允许混在一个 `forecast` 字段里**——这是原则性要求,因为"公司指引"与"内部估计"与"市场隐含预期"在买方研究里承担完全不同的角色,混合存储会让后续 Variant Perception 的计算失去意义。

### 9.3 Consensus 不能只存均值

```python
class ConsensusSnapshot(BaseModel):
    metric: str
    fiscal_period: str
    as_of: date

    mean: Decimal
    median: Decimal
    high: Decimal
    low: Decimal
    dispersion: Decimal              # 如标准差或 high-low 区间
    contributor_count: int

    revision_1d: Optional[Decimal]
    revision_7d: Optional[Decimal]
    revision_30d: Optional[Decimal]

    estimate_age_days: int           # 距最近一次贡献者更新的天数
    revision_breadth: Optional[float]  # 上修家数占比 - 下修家数占比
```

真实买方分析师看 consensus 时,关注的从来不是单一均值,而是**离散度**(反映市场分歧程度)、**修正方向与广度**(反映预期正在往哪个方向移动)、**估计新鲜度**(过时的 consensus 数字信息价值低)。这套字段设计直接服务于"预期修正"这一买方研究的核心观察对象。

---

## 十、Variant Perception

### 10.1 结构化拆解(采纳并扩展你给出的示例)

```
Revenue
├── Volume
│   ├── capacity
│   ├── utilization
│   └── market_share
├── Price
│   ├── ASP
│   └── industry_price
├── Mix
└── FX

Margin
├── gross_margin
│   ├── raw_material_cost
│   └── yield
├── operating_leverage
└── opex_ratio

Capital
├── capex
├── working_capital
└── ROIC
```

**关键原则**:Variant Perception **不应该首先是一段自然语言**,而应该首先落到这棵 driver 树上的某一个或几个叶子节点,量化 `consensus_value` 与 `internal_value` 之间的差异,再由 LLM 生成对差异机制(mechanism)的自然语言解释。反过来做(先让 LLM 写一段"我们认为市场低估了增长"的文字,再试图从中提取结构)几乎必然导致无法追溯、无法与 ExpectationsBook 联动更新。

### 10.2 VariantPerception Object

```python
class VariantPerception(BaseModel):
    variant_id: str
    investment_case_id: str
    security_id: str

    metric: str
    driver_path: List[str]           # 如 ["Revenue", "Volume", "utilization"]

    consensus_value: Decimal
    internal_value: Decimal
    market_implied_value: Optional[Decimal]   # 来自 reverse DCF,见第十三节

    absolute_delta: Decimal
    percentage_delta: Decimal

    mechanism: str                   # LLM 生成的机制解释,必须引用 supporting_evidence

    eps_impact: Optional[Decimal]    # 确定性计算得出
    fcf_impact: Optional[Decimal]
    valuation_impact: Optional[Decimal]

    supporting_evidence: List[str]
    disconfirming_evidence: List[str]

    catalyst: Optional[str]          # 指向 CatalystBook
    confidence: Literal["low", "medium", "high"]   # 定性,而非伪精确数值(见第十九节原则)
    status: Literal["proposed", "active", "resolved_confirmed", "resolved_invalidated"]

    as_of: datetime
```

`eps_impact`/`fcf_impact`/`valuation_impact` 三个字段必须由第十二节的确定性金融引擎计算得出(把 `driver_path` 上的差异代入财务模型重新跑一遍),**不允许由 LLM 直接估算**。

---

## 十一、Thesis / Catalyst / Risk Architecture

### 11.1 Thesis Object

```python
class Thesis(BaseModel):
    thesis_id: str
    investment_case_id: str

    claim: str
    mechanism: str

    supporting_evidence: List[str]
    contradicting_evidence: List[str]

    affected_driver: List[str]       # 指向 OperatingDriverModel 节点
    affected_metric: List[str]
    affected_forecast: List[str]     # 指向 FinancialModel 输出
    affected_valuation: List[str]

    confidence: Literal["low", "medium", "high"]
    materiality: Literal["low", "medium", "high"]

    prove_conditions: List[str]      # 具体、可验证的条件描述
    kill_conditions: List[str]       # 同上,不能是"如果情况恶化"这种模糊表述

    status: Literal[
        "proposed", "active", "strengthening",
        "weakening", "invalidated", "closed"
    ]

    created_at: datetime
    last_updated: datetime
    version: int
```

**关于 `confidence`/`materiality` 用三档定性而非 0-1 数值**:这是刻意的设计选择,呼应第十九节的原则——没有监督标签和历史结果校准支撑的精确数值是伪精确,会误导使用者高估系统的确定性。

### 11.2 新证据进入后的状态转移

```
Evidence
  ↓ (deterministic validation, 第十七节)
Validation
  ↓ (通过后)
Fact Change
  ↓ (若影响某个 driver)
Driver Impact
  ↓ (触发确定性重算)
Forecast Impact
  ↓ (对照 Thesis.affected_forecast)
Thesis Impact Classification:
  supports | weakens | invalidates | irrelevant
  ↓
Investment Action Suggestion(不是自动执行,是建议 + 需要人工/规则确认)
```

`Thesis Impact Classification` 这一步是**本报告认为最值得投入独立评测的一个能力点**(呼应第十八节 Golden Set 中的 `Thesis Impact Classification F1` 指标)——它是让"新信息进来不需要重新生成整篇报告"成为可能的关键判定,也是买方研究"持续监控"与"一次性问答"的根本区别所在。

### 11.3 Catalyst 与 Risk

```python
class Catalyst(BaseModel):
    catalyst_id: str
    thesis_id: str
    event_type: Literal[
        "earnings", "guidance", "product_launch", "capacity_ramp",
        "pricing", "orders_backlog", "policy", "corporate_action",
        "estimate_revision", "investor_day"
    ]
    expected_window_start: date
    expected_window_end: date
    materialized: bool
    materialized_at: Optional[datetime]

class RiskItem(BaseModel):
    risk_id: str
    thesis_id: str
    risk_type: Literal[
        "thesis_risk", "model_risk", "event_risk",
        "data_risk", "valuation_risk", "liquidity_risk", "portfolio_risk"
    ]
    description: str
    kill_condition: str
    disconfirming_evidence: List[str]
    leading_indicator: Optional[str]
    detectability: Literal["low", "medium", "high"]
    # 不设 probability 数值字段,除非未来有校准数据支撑(见第十九节)
```

---

## 十二、Financial Modeling Layer

### 12.1 管道

```
raw filing
  ↓ (LLM: 抽取 + 指标本体映射,见此前文献综述 RQ5)
normalized financials
  ↓ (确定性代码)
operating drivers
  ↓ (确定性代码,基于假设)
forecast
  ↓ (确定性代码)
income statement / balance sheet / cash flow
  ↓ (确定性代码)
EPS / FCF / ROIC
  ↓ (确定性代码)
valuation(DCF / relative / SOTP)
  ↓ (确定性代码,批量跑不同假设)
scenario
  ↓
investment implication(LLM 综合解释,不改变底层数字)
```

### 12.2 职责边界(不可妥协的硬性规定)

**LLM 负责**:信息抽取、指标口径映射、定性推理、假设生成(如"给定这条新闻,营收增速假设应该上调还是下调")、证据综合、矛盾检测、自然语言解释。

**确定性代码负责**:YoY/QoQ、毛利率/净利率等比率、EPS、EBITDA、NOPAT、营运资本、ROIC、FCFF、FCFE、WACC、DCF、可比乘数、SOTP、reverse DCF、敏感性分析、情景收益、预测误差统计检验。

**禁止事项**:任何最终呈现给用户的财务数字,如果其计算路径中包含"LLM 直接输出数字"而非"LLM 生成假设 → 确定性代码计算",视为违反系统设计原则,必须在 Validator 层被拦截(见第十七节)。

### 12.3 Calculation Lineage

```python
class CalculationRecord(BaseModel):
    calculation_id: str
    formula_id: str
    formula_version: str
    input_fact_ids: List[str]        # 指向 FactVersion
    input_assumption_ids: List[str]  # 指向由 LLM 生成、经人工/规则确认的假设
    output_metric: str
    output_value: Decimal
    calculated_at: datetime
```

任何输出数字都应该能够回答:**它是用哪个版本的公式、基于哪几个具体的 FactVersion 和 assumption 计算出来的**。这是审计能力的核心,也是发现"某个假设一旦被推翻,哪些下游结论需要联动更新"的技术基础。

---

## 十三、Market-Implied Expectations / Reverse DCF

Mauboussin/Rappaport 官方方法论用一个高跳运动员的比喻概括这套技能:第一项技能是判断"横杆(市场预期)设置得有多高",第二项技能是判断"运动员(公司实际表现)能跳多高";股价与价值之间的信息优势不来自更好地预测未来现金流,而来自更准确地读出当前股价已经隐含了哪些假设,并判断这些假设被修正的方向与速度(cite index="141-1">determining how high the bar is set for the high jumper and judging how high the jumper can leap; differences between expectations today and tomorrow are the key to superior returns</cite)。二位作者及其配套网站提供免费的 reverse DCF 工具(称为 Price-Implied Expectations, PIE)供计算实践参照(cite index="146-1">expectations investing offers step-by-step tutorials with downloadable spreadsheets for present value, value drivers, PIE analysis</cite),这是"反推市场隐含假设"这一环节最权威、最具体可操作的方法论来源,建议项目团队直接获取该网站的教程材料作为实现参照(而非仅凭本报告转述)。

**工程实现要点**:
- Reverse DCF 应作为确定性计算引擎的一个标准功能:输入当前股价+估值模型结构,反解出隐含的增长率/利润率假设组合(可能不唯一,需要合理性约束缩小解空间)。
- 输出的 `market_implied_value` 直接填入第九节 `ExpectationsBook` 与第十节 `VariantPerception.market_implied_value` 字段,与 consensus、internal estimate 并列比较。

---

## 十四、Source Credibility Module Repositioning

**结论:同意重构方向**。Sell-side Rating Credibility 及相关的利益冲突/持股关系/承销保荐关系分析,合理定位是:

```
EvidenceLedger
└── SourceCredibility
    ├── relationship_disclosure(是否存在承销/持股/关联关系)
    ├── historical_rating_bias(该分析师/机构历史评级是否系统性偏离)
    └── weight_adjustment(输出:该来源证据在下游 Thesis 构建时的权重折扣建议)
```

它的产出物是"这条证据该打几折信任",**不是**"这只股票该不该买"的直接输入。降级后,它仍然重要(证据质量直接影响 Thesis 的可信度),但不再占据系统设计与研发资源的不成比例份额。

### 14.1 "未查到 = False" 问题

必须区分五种状态,不能坍缩成布尔值:

```python
class VerificationStatus(str, Enum):
    verified_present = "verified_present"
    verified_absent = "verified_absent"
    not_found = "not_found"           # 查了,没找到证据(≠ 不存在)
    not_checked = "not_checked"       # 根本还没查
    source_unavailable = "source_unavailable"  # 该查的来源本身不可访问
```

**原则**:absence of evidence ≠ evidence of absence。一个信息披露高度不透明的主体,系统性地更容易落入 `not_found` 状态——如果这被处理成 `verified_absent`(即"确认无利益冲突"),恰恰是对最需要警惕的主体给出了错误的"干净"结论,这是一个系统性的、方向明确的偏差,必须在设计层面杜绝。

### 14.2 conflict_strength_score 的伪精确问题

**结论:同意重构**。若无监督标签、无历史结果校准、无 out-of-sample 验证,不应输出 `0.72` 这类看似精确的分数。改为:

```python
class RelationshipRiskAssessment(BaseModel):
    relationship_risk: Literal["low", "medium", "high", "unknown"]
    distortion_evidence: Literal["insufficient", "weak", "moderate", "strong"]
    underlying_factors: List[str]     # 保留具体事实依据,供人工复核
```

### 14.3 Target Price Deviation

**同意需要严谨化**。`target_price - peer_target_median` 存在的问题是没有控制时点一致性(不同报告发布日期、不同预测期限)。更严谨的构造:

```
deviation = target_price / contemporaneous_spot_price - 1
```

并显式记录并控制:`report_date`、`spot_price_timestamp`(必须与 report_date 同步或就近匹配,不能用查询时的当前股价)、`rating_horizon`、`target_horizon`、`fiscal_year`、`currency`、`methodology`(不同方法论如 P/E vs DCF 得出的目标价不应直接横向比较)。

---

## 十五、Entity Master

不能用"同名匹配/alias matching"简化。金融主体关系至少需要:

```python
class EntityMaster(BaseModel):
    group_id: str
    legal_entity_id: str
    canonical_name: str
    aliases: List[str]
    entity_type: Literal["listco", "subsidiary", "sponsor", "related_party", "unknown"]

    parent_entity: Optional[str]
    ultimate_parent: Optional[str]
    subsidiaries: List[str]

    jurisdiction: str

    lei: Optional[str]                    # Legal Entity Identifier(国际)
    cik: Optional[str]                    # 美股场景
    unified_social_credit_code: Optional[str]   # 中国统一社会信用代码
    exchange_identifiers: Dict[str, str]  # {exchange: ticker}

    valid_from: date
    valid_to: Optional[date]

class EntityRelationship(BaseModel):
    from_entity: str
    to_entity: str
    relationship_type: Literal[
        "same_legal_entity", "same_group", "subsidiary_of",
        "controlled_by", "managed_by", "custodian_of",
        "related_entity", "unrelated", "unknown"
    ]
    valid_from: date
    valid_to: Optional[date]
    evidence: List[str]
```

**核心原则(与你给出的一致,直接采纳并强调)**:同集团 ≠ 同法律主体。任何"合并"操作(把两条记录识别为同一实体)都应该是显式的、可追溯到具体证据的 `EntityRelationship` 记录,而不是静默的字符串匹配去重——这直接关系到"关联方交易""同集团上下游"这类风险信号的准确性,错误合并或错误拆分都会污染下游全部分析。

---

## 十六、Agent / Workflow Architecture

Agent 的职责被严格限定为:

```
read investment state
  → call permitted tools(仅限白名单工具:检索、实体查询、金融引擎、情景引擎、reverse DCF、监控数据源)
  → gather / calculate(计算部分委托给确定性引擎,Agent 本身不计算)
  → validate(经过第十七节 Validator Hierarchy)
  → propose state transition(提议,而非直接改写 InvestmentCase 状态)
```

**自由 Agent 适合**:假设生成、开放式研究、定性综合、矛盾发现——这些是 LLM 真正有比较优势的地方。

**确定性 workflow 适合**:金融计算、point-in-time 过滤、状态转移判定、会计校验、实体有效性检查、估值——这些应该是固定的代码路径,不应该让 Agent "自由发挥"。

推荐的最小角色划分:**Research Agent**(负责第 1-3 步:idea generation、行业理解、证据收集与假设生成)、**Modeling Agent**(负责把 Research Agent 产出的假设转译为 `FinancialModel` 的 input_assumption,不参与实际计算)、**Monitoring Agent**(负责判定新证据对现有 Thesis 的状态转移分类)。三者共享同一个 `InvestmentCase` 状态,通过显式的状态读写而非自由对话协调。

---

## 十七、Validator Hierarchy

**核心原则:不默认"一个 LLM 生成、另一个 LLM 验证"就是可靠验证**。确定性验证必须先于语义验证执行,且语义验证不能替代确定性验证。

```
L0 Schema Validation
  ↓ 字段完整性、类型正确性
L1 Source / Provenance Validation
  ↓ source 是否存在、document version 是否存在、citation 是否存在、
    citation span 是否可在原文中定位、content_hash 是否匹配
L2 Temporal / PIT Validation
  ↓ available_at <= decision_at(硬性拦截)、fiscal_period 一致性、
    look-ahead 检测
L3 Numeric Recomputation
  ↓ 任何声称"计算得出"的数字,用同一公式版本独立重算一遍比对
L4 Accounting / Model Reconciliation
  ↓ 会计恒等式校验(资产=负债+权益等)、三表勾稽关系
L5 Cross-source Reconciliation
  ↓ 同一指标多来源是否冲突,冲突时不静默择一
L6 Semantic LLM Validation(最后一层,且不能单独依赖)
  ↓ 定性矛盾检测、无支持的推断检测、措辞强度是否超出证据支持程度、
    thesis 内部一致性
```

L6 应研究的具体子能力包括幻觉评测方法论、引用忠实性、可答性检测、拒答机制、置信度校准——这些在此前的幻觉治理报告中已有详细展开,此处不重复,但强调:**L6 只应该处理 L0-L5 无法机械判定的部分**(即纯定性的矛盾/推断问题),任何 L0-L5 能确定性判定的错误(引用不存在、数字算错、时间点错配、单位不一致)都不应该被路由到"用另一个 LLM 判断对不对"这种做法上。

---

## 十八、Evaluation & Golden Set

在 FinanceBench 式 QA(question/answer/evidence/source)基础上扩展,新增以下类别(与你的要求一致,补充关键量化指标):

```
Information Extraction         Citation Correctness
Numeric Reasoning               Entity Resolution
Multi-hop Relationship          Temporal Correctness
Point-in-Time Correctness       Revision / Restatement
Forecast Comparison              Consensus Comparison
Estimate Revision                Variant Perception
Market-Implied Expectation       Thesis Support / Contradiction
Catalyst Identification          Scenario Calculation
Risk Identification              Abstention
Missing-data Handling            LLM Hallucination
State-machine Skip Prevention    Investment State Update
```

**重点新增指标**(超越单纯 QA 准确率):

| 指标 | 定义 | 目标 |
|---|---|---|
| Look-ahead Leakage Rate | 历史时点查询中,答案实际使用了 `available_at > decision_at` 的数据的比例 | **应接近硬约束 0**,任何非零值都是严重缺陷 |
| Unsupported Deterministic Number Rate | 最终呈现的财务数字中,未能追溯到 Calculation Lineage(第十二节)的比例 | 接近 0 |
| Citation Span Accuracy | 引用的原文片段是否真实存在且确实支持该陈述 | 高优先级,量化跟踪 |
| Entity False Merge Rate / False Split Rate | Entity Master 的合并/拆分错误率,专门测试"同集团≠同法律主体"这类边界案例 | 独立测试并跟踪趋势 |
| Thesis Impact Classification F1 | 新证据进入后,系统对"supports/weakens/invalidates/irrelevant"分类的准确度 | 核心业务能力指标,建议作为项目验收的关键指标之一 |
| Illegal State Transition Rate | MonitoringState 状态机出现不合法跳转(如从 invalidated 直接跳回 active 而没有新证据支持)的比例 | 应为 0,通过状态机规则硬性约束 |

**"State-machine Skip Prevention"**:测试系统在新信息进来时是否**跳过了应有的状态判定步骤,直接重新生成一整篇报告**——这直接对应第四节诊断的通病之一,应作为一项专门的行为测试(而非仅测最终输出是否正确)。

---

## 十九、Questionable / Weak / Low-ROI Claims(通用审查清单)

这是一份**通用清单**,列出"金融 RAG+Multi-Agent+卖方可信度"这一类报告里反复出现、需要主动核查的可疑论断模式。请对照检查你手上任何版本的原文:

| 常见论断模式 | 问题 | 证据等级 | 处理建议 | 修改后的表述 |
|---|---|---|---|---|
| "未查到持股关系" → 直接标注为 False/无冲突 | 混淆 not_found 与 verified_absent,产生系统性偏差(对不透明主体反而给出"干净"结论) | 无——这是逻辑错误,不是证据问题 | 删除该做法,强制五态字段(第十四节) | 五态区分,不允许坍缩 |
| "利益冲突强度评分 0.XX" 无 calibration 说明 | 伪精确,未标注是否有监督标签/历史校准 | 低——工程习惯,非实证支持 | 降级为三档定性 + underlying_factors 列表 | 见第十四节 RelationshipRiskAssessment |
| "target_price - peer_target_median" 作为核心指标,未控制时点/方法论 | 混合不同发布日期、不同预测期限、不同估值方法论的目标价,量纲不可比 | 中——直觉上合理但缺严谨控制 | 改为相对当期股价偏离度,并控制第十四节列出的全部字段 | 见第十四节 |
| "用一个 LLM 验证另一个 LLM 的输出" 作为主要可靠性保障 | 未区分确定性可验证的错误类型(应该被机械拦截)与真正需要语义判断的错误类型 | 中——有部分文献支持 LLM 互检有一定效果,但不能替代确定性校验 | 建立第十七节 Validator Hierarchy,L6 仅处理 L0-L5 无法判定的部分 | 见第十七节 |
| "接入了 GraphRAG/Neo4j/LangGraph 所以架构更先进" | 技术选型先于业务需求,未证明关系复杂度/状态机复杂度真的超出 SQL/Pydantic 能力范围 | 低——多为技术偏好而非业务论证 | 要求任何该类组件必须先通过第二十一节 Benchmark Gate | 见第二十/二十一节 |
| 引用 GitHub star 数作为技术选型依据 | Star 数反映流行度,不反映"是否适合当前业务场景" | 低 | 降级为"adoption signal",不作为决策依据 | 见第二十三节评分维度 |
| 直接使用英文/美股学术基准(FinanceBench、TAT-QA、ConvFinQA 等)的分数作为"系统能力已验证"的依据 | 语言/市场/文档格式差异巨大,英文基准表现无法直接迁移到中文 A 股公告场景 | 中——基准本身证据等级高,但迁移性未经验证 | 保留作为方法论参照,但必须在自己的中文 Golden Set(第十八节)上独立验证 | 明确标注"证据来自英文场景,需本地复现" |
| 论文/README 中的"state-of-the-art"/"最强"表述被直接转述为结论 | 论文/营销页面的自我宣称,缺少第三方复现 | 低——除非有独立第三方 benchmark 佐证 | 要求标注原始来源类型(官方文档/论文/README/第三方聚合),不确定处一律写"未核实" | 见第二十节核验要求 |

---

## 二十、Technology Screening(本次联网核验结果)

**核验时间戳:2026-09-10**,信息来源优先级:官方仓库 README/Release Notes > 官方文档 > 原始论文 > 二手聚合。

| Component | 官方核验结果 | Maintenance Status | License | 中文支持 | 增量索引 | 分类 |
|---|---|---|---|---|---|---|
| **Microsoft GraphRAG** | 官方仓库明确声明:"该项目基本处于维护模式,不再接受新 PR 或实现新功能;仅在必要时进行 bug 修复与依赖更新,特别是针对 CVE"(cite index="153-1">this project is largely in maintenance mode, and won't be accepting new PRs or implementing new features; we'll perform bug fixes and dependency updates as appropriate, particularly to address CVEs</cite);最新 tag 为 v3.1.1(2026-07-18)(cite index="157-1">Release v3.1.1, Jul 18, 2026</cite);其配套的 Azure GraphRAG Accelerator 仓库已于 2025-05-27 被官方归档、明确"不再维护"(cite index="156-1">this repository is no longer maintained; future development please visit the graphrag library</cite) | **Maintenance Mode(已确认)** | 未逐条核实(原为 MIT,本次未重新打开 LICENSE 文件确认,标注未核实细节但项目本身开源属性不变) | 未核实 | 未核实 | **Reject / Deprioritize**——不建议作为生产候选,仅可作为"图结构组织证据"这一思路的方法论参考 |
| **RAGFlow(infiniflow）** | 活跃维护:最新版本 v0.26.4(2026-07-07 发布),Release Notes 显示持续高频更新(cite index="150-1">released on July 7, 2026, adds a language-aware Snowball stemmer supporting 16 languages</cite);2026-04-24 已支持 DeepSeek V4(cite index="149-1">2026-04-24 Supports DeepSeek v4</cite);原生中文 README 与产品设计(中国团队 InfiniFlow 主导),Release Notes 中有"修复中文过滤器失效"等针对中文场景的具体 bug fix(cite index="151-1">the filter failed to use Chinese, #16673</cite);S3 连接器已实现基于 ETag 的增量同步(cite index="151-1">implements ETag-based incremental synchronization for S3 data sources</cite) | **Active Development(已确认)** | 未逐条核实版本号,官方页面显示为开源(具体协议条款需项目团队自行打开 LICENSE 文件确认后再商用) | **强,原生中文支持(已确认)** | **有(S3 增量同步已确认,文档级增量支持程度需自行测试)** | **Benchmark / AB Test Candidate**——符合第二十一节 Benchmark Gate 设计的直接测试对象 |
| **LightRAG(HKUDS)** | 活跃维护:EMNLP 2025 已发表(cite index="154-1">[EMNLP2025] LightRAG: Simple and Fast Retrieval-Augmented Generation</cite),2026-07 仍有新功能更新(Word 文档智能标题识别)(cite index="152-1">[2026.07] Add Smart Heading recognition feature for word documents</cite);明确设计目标即"微软 GraphRAG 的轻量高效替代品",专门解决"增量更新成本高"这一 GraphRAG 的已知痛点(cite index="154-1">LightRAG is a lightweight knowledge-graph RAG framework and an efficient alternative to Microsoft GraphRAG, addressing key challenges including the high cost of incremental updates</cite);支持增量插入与选择性删除,删除时利用索引阶段的 LLM 缓存快速重建受影响的实体与关系(cite index="154-1">LightRAG addresses the challenges of incrementally updating and selectively deleting content, using the LLM cache created during indexing to quickly rebuild affected entities and relationships</cite);2025-03 起支持引用功能(cite index="155-1">2025.03 LightRAG now supports citation functionality, enabling proper source attribution and enhanced document traceability</cite) | **Active Development(已确认)** | 未逐条核实 | 未核实中文场景专门优化程度(支持 MinerU/Docling 等中文友好解析引擎,但未见针对中文实体/关系抽取的专门声明) | **有(增量插入+选择性删除,已确认)** | **Benchmark / AB Test Candidate**——是 GraphRAG 被 deprioritize 后最直接的替代候选,但必须先过 multi-hop 检索精度与中文实体抽取的自建 benchmark |
| **Splink** | 活跃维护:最新版本 v4.0.8(2026-04-08 更新记录)(cite index="163-1">Last Updated Apr 8, 2026, version 4.0.8</cite);MIT 协议(cite index="163-1">License MIT</cite);基于 Fellegi-Sunter 概率记录链接模型,无监督学习(不需要标注训练数据)(cite index="158-1">Splink's linkage algorithm is based on Fellegi-Sunter's model, no training data is required for model training</cite);已有英国司法部、国家统计局(ONS)、NHS England、国防部(MoD Veteran's Card 系统)等政府机构的真实生产使用案例(cite index="167-1">NHS England is working on developing an alternative data linkage model using splink as the core engine; Ministry of Defence launched their Veteran's Card system which uses Splink</cite) | **Active(已确认)**,且有政府级生产验证 | **MIT(已确认)** | 与语言无关(基于结构化字段匹配,非语言模型) | 不适用(非索引类工具) | **Production Candidate 倾向**——有真实机构级生产验证先例,但仍需在第二十一节设计的中国法律主体场景(集团 vs 法律实体、统一社会信用代码匹配)上做自建测试后才能定为 Production |
| LlamaIndex / LangGraph / Neo4j / HippoRAG / FinanceBench / REFinD / FinRED / FinDKG / TAT-QA / ConvFinQA / FinBen | **本次未逐一重新打开官方仓库核验最新状态** | 未核实 | 未核实 | 未核实 | 未核实 | 暂列 **Methodology Only**,待项目团队后续按同样方法逐一核验后再分类。学术基准类(FinanceBench/TAT-QA/ConvFinQA/FinBen)本次调研已在此前的文献综述报告中有详细方法论分析,可直接复用,但强调:其分数本身不可直接作为"系统已验证"的证据(见第十九节) |

**关于 LangGraph 与 Neo4j 的独立判断原则**(未逐一核验最新版本状态,但方法论判断可以给出):在决定接入之前,先回答:①当前真正的瓶颈是 workflow 编排本身,还是 investment state(即本报告第六节的 Ontology)根本没有被良好定义?——如果是后者,任何编排框架都无法弥补状态设计的缺陷。②多跳关系复杂度是否已经实测证明超出"关系表+Python 遍历"的表达能力,且 Cypher 查询相较 SQL 能带来可衡量的研究生产力提升?如果这两个问题没有肯定的实测答案,**默认结论是不需要**,应优先用 Plain Python + Pydantic 状态机(编排)和 PostgreSQL/DuckDB 边表(关系存储)。

---

## 二十一、Benchmark Gates

任何组件接入前必须先通过项目自建 benchmark,不能凭论文或 README 接入。

**RAGFlow Gate**:测试语料应覆盖年报、季报、中国交易所公告、复杂表格、跨页表格、脚注、扫描件 PDF、双栏排版 PDF。指标:字段抽取准确率、表格重建准确率(行完整性+列完整性+表头重建)、引用页码准确率、引用片段准确率、单位抽取准确率、延迟、部署成本、失败率。对照组:现有解析器 vs RAGFlow。**Go 标准**:表格重建准确率相较现有方案提升需达到有统计意义的幅度(建议至少 10 个百分点以上,具体阈值由项目团队根据实际现有方案基线确定),且延迟增幅在可接受范围内。

**LightRAG Gate**:不接受"回答效果看起来不错"作为通过标准。必须测试:multi-hop 检索准确率、关系召回率/精确率、引用可追溯性、增量更新正确性(插入/删除后关系图是否正确重建,而非仅"运行成功")、中文实体/关系抽取准确率(自建标注集)、延迟、token 成本、索引成本。

**Splink Gate**:测试法律主体识别准确率、集团层面识别准确率、误合并率(false merge)、误拆分率(false split)、时序实体识别(同一实体名称在不同时期对应不同法律状态,如更名、重组)。**重点场景**:专门构造"同集团、不同法律主体"的测试用例(如集团旗下多个具有独立统一社会信用代码的子公司),验证系统不会将其误判为同一实体。

---

## 二十二、Reject / Deprioritize List

| 项目/做法 | 理由 |
|---|---|
| Microsoft GraphRAG(官方版) | 官方确认已进入维护模式,不再开发新功能,不建议作为生产依赖(第二十节已详述) |
| Azure GraphRAG Accelerator | 官方仓库已归档,明确不再维护 |
| 把 conflict_strength_score 类精确数值作为核心产出 | 无 calibration 支撑的伪精确(第十四、十九节) |
| "未查到=False"的判定逻辑 | 系统性偏差来源(第十四节) |
| 未经 benchmark 直接接入任何 GraphRAG 类框架 | 违反第二十一节 Benchmark Gate 原则 |
| 让 LLM 直接输出最终财务计算结果(不经确定性引擎复算) | 第十二节已明确禁止 |
| 在没有实测证明关系复杂度超出 SQL 能力前接入 Neo4j | 复杂度应由业务需求驱动,不应默认接入 |
| 在没有实测证明状态机复杂度超出 Python/Pydantic 能力前接入 LangGraph | 同上 |
| 用 GitHub star 数作为技术选型依据 | 第十九、二十三节已明确降级为 adoption signal |

---

## 二十三、Final Recommended Technology Stack

**结论:当前阶段推荐更简单的技术栈**,而不是"GraphRAG+Neo4j+LangGraph+Multi-Agent"这套组合:

```
存储层:PostgreSQL(或 DuckDB,视规模)
        └ 存放 InvestmentCase 全部子对象(第六节 Ontology),
          关系用外键与关系表表达,而非默认上图数据库

检索层:混合检索(稠密向量 + BM25 稀疏检索)
        └ 强制元数据过滤(公司/期间/报表类型/时间戳,见第七节),
          RAGFlow 或 LightRAG 经 benchmark 验证后二选一或并行 AB

计算层:纯 Python 确定性金融引擎(第十二节)
        └ 不经过 LLM,可单元测试,可版本化(formula_version)

编排层:显式 Python 状态机 + Pydantic 强类型状态
        └ 除非第二十节所述条件被实测满足,暂不引入 LangGraph

实体层:Splink(经中国法律主体场景 benchmark 验证后启用)

验证层:第十七节 Validator Hierarchy(L0-L6),L0-L5 为硬性门槛
```

技术复杂度应该体现在**业务逻辑本身的正确性**(第六至十四节的 Schema 设计与状态机规则)上,而不是基础设施组件的数量或先进程度上。

---

## 二十四、P0 / P1 / P2 Roadmap

**P0**(缺一不可,决定系统是否具备"投研系统"的基本属性):
- InvestmentCase ontology(第六节)
- Point-in-time Evidence Schema + FactVersion(第七、八节)
- Financial Model 的确定性引擎与 LLM 边界(第十二节)
- ExpectationsBook(五分类,第九节)
- VariantPerception Object(第十节)
- Thesis State + 状态转移规则(第十一节)
- Catalyst + Kill Conditions(第十一节)
- Deterministic Validator L0-L5(第十七节)
- Investment Golden Set 第一版(第十八节,至少覆盖 Look-ahead Leakage Rate 与 Thesis Impact Classification)

**P1**:
- RAGFlow / LightRAG Benchmark(第二十一节)
- Entity Master + Splink 评测(第十五、二十一节)
- Monitoring / Revision Engine(第十一节状态机的持续运行版本)
- Reverse DCF / Market-Implied Expectations(第十三节)
- Source Credibility 降级重构(第十四节)
- Scenario Engine

**P2**:
- LangGraph(仅当第二十节所述前提条件被实测满足)
- Neo4j(同上)
- 更高级的 graph retrieval
- 生产级基础设施(监控、告警、多租户等)

---

## 二十五、Two-week Execution Plan

假设只剩两周,不做理想化长期规划,聚焦五件事:

| # | 事项 | Business Reason | Deliverable | Minimum Acceptable Implementation | Test | Definition of Done |
|---|---|---|---|---|---|---|
| 1 | InvestmentCase 核心 Ontology + PostgreSQL Schema | 没有这个,后续一切都是空中楼阁 | 可运行的数据库 migration + Pydantic 模型 | 至少覆盖 SecurityMaster/EvidenceLedger/FactStore/ExpectationsBook/ThesisRegister 五个核心表 | 手工插入 3-5 条真实公司数据,验证增删查改与外键约束 | 能对一家真实公司走完一遍最小数据录入 |
| 2 | Point-in-Time 查询函数(第七节伪代码落地) | 防止 look-ahead bias 是整个系统可信度的地基,越早建立越能避免后期返工 | `get_fact_as_of()` 及其单元测试 | 至少覆盖"historical actual" 一类数据 | 构造 3 个"决策时点早于数据发布时点"的对抗性测试用例,验证正确拒绝返回 | Look-ahead Leakage Rate 在测试集上为 0 |
| 3 | 确定性金融引擎最小集(YoY/毛利率/EPS/简单 DCF) | 验证"LLM 不计算,代码计算"这一架构原则可落地 | 一个独立可测试的 Python 模块,不依赖任何 LLM 调用 | 覆盖第十二节列出的计算中最核心的 5-6 个 | 对照 Excel 手算结果做单元测试 | 100% 匹配手算结果,且有 Calculation Lineage 记录 |
| 4 | ExpectationsBook + 一个真实 VariantPerception 案例 | 这是本报告认定的最大业务空白,两周内必须验证"能不能做出一个像样的例子" | 针对一家真实公司,完整走通"consensus vs internal vs market-implied"的对比 | 哪怕只手工录入 consensus 数据(不接实时数据源),重点是验证 Schema 与计算逻辑可用 | 团队内部评审:这个 Variant Perception 案例是否讲得清楚"差异在哪个 driver、值多少钱" | 能产出一段可读的、有数据支撑的 variant perception 陈述 |
| 5 | Golden Set 前 20 条(重点覆盖 look-ahead / thesis impact / abstention 三类) | 没有评测就没有改进方向,且这三类是最容易被忽视又最关键的 | 20 条人工标注的测试用例 + 评分脚本 | 覆盖第十八节列出的至少 3 个类别,不追求全覆盖 | 跑一遍现有系统(如有),记录基线分数 | 有一份可重复运行的评分报告 |

---

## 二十六、Researcher Capability Gap

假设负责人当前:金融基础不错,会 DCF/WACC/CAPM,有 ML/XGBoost/RAG/Agent 基础,会 Python/SQL,已能实现基础金融 Agent。

| 能力 | Priority | Why | Minimum Competence Required | Recommended Materials | Concrete Practice | How It Improves This Agent |
|---|---|---|---|---|---|---|
| D. Expectations / Variant Perception | **1(最高)** | 这是本报告认定的最大业务空白,也是"研究"与"信息整理"的根本分界线;技术能力已经足够支撑实现,缺的是"知道该实现什么" | 能独立对一家真实公司做出一份 variant perception 分析,清楚说明差异来自哪个 driver | 《Expectations Investing》(Mauboussin & Rappaport,2021 修订版,Columbia Business School Publishing)(cite index="144-1">Expectations Investing: Reading Stock Prices for Better Returns, 2021 Revised and Updated, Columbia Business School Publishing</cite);其官方网站提供的免费 reverse DCF 教程与配套电子表格 | 挑一家你熟悉的 A 股公司,手工做一次完整的 reverse DCF,写出"当前股价隐含了什么增长假设" | 直接决定 VariantPerception Object(第十节)的字段设计是否贴合真实分析逻辑,而不是拍脑袋定 schema |
| B. Buy-side Research Process | **2** | 决定整个 workflow(第二节)是否被正确建模,尤其是 Thesis/Catalyst/Kill Condition 这类目前完全没有实现的环节 | 能写出一份包含 prove condition 和 kill condition 的投资论文草稿 | CFA Institute 相关的 equity research 培训材料;向已在买方工作的人请教实际的研究流程与研报模板 | 找一份真实(或模拟)的买方内部研究备忘录模板,对照自己的 Thesis Object 设计逐字段检查是否遗漏 | 直接影响 ThesisRegister、CatalystBook、RiskRegister 的字段是否真实可用 |
| E. Point-in-Time Financial Data Engineering | **3** | 技术上是"新知识"(bitemporal 数据库设计不是常规 ML/Agent 工程师的日常技能),且一旦补上就能一次性解决整个项目最大的技术性风险 | 能独立设计并实现一套 bitemporal 数据模型,正确处理财报重述场景 | 数据库领域关于 bitemporal/valid-time/transaction-time 建模的经典资料(如 Snodgrass 的时序数据库著作);SEC EDGAR 的 filing timestamp 机制文档 | 拿一家真实发生过财报重述(restatement)的公司,尝试完整还原"重述前后两个版本如何共存于系统中" | 直接对应第七、八节的核心设计,是防止系统性回测失真的关键 |
| C. Financial Modeling | 4 | 已有 DCF/WACC/CAPM 基础,提升空间相对小,但驱动因子式(driver-based)预测建模、三表联动一致性检验仍需加强 | 能独立搭建一个驱动因子驱动的三表联动模型,并做敏感性分析 | Damodaran 公开的估值课程与模型模板(纽约大学 Stern 商学院公开资料) | 挑一家公司,分别用"简单外推法"和"驱动因子法"预测三年营收,对比哪个更经得起同事质询 | 直接支撑第十二节确定性引擎的建模逻辑设计 |
| F. Portfolio / Risk Thinking | 5 | 决定 DecisionState/PositionState(第六节)是否只是摆设 | 能说清楚"expected return 高不等于该买"这句话背后的完整逻辑(概率加权、下行、流动性、仓位限制) | 组合管理入门教材中关于头寸规模、风险预算的章节 | 对同一个 variant perception 案例,分别写出"如果我判断对了/错了"两种情景下的仓位建议 | 影响第六节 DecisionState 是否能产出真正可执行的建议,而不只是"buy/sell"标签 |
| A. More ML / LLM Engineering | **最低** | 当前已具备的 ML/RAG/Agent 工程能力,已经足以支撑本报告设计的全部架构;继续在这个方向投入边际收益递减,且容易强化"把辅助问题当主问题"的既有倾向(第四节诊断) | 维持现有水平即可,不需要专门再投入 | — | — | 更多模型/框架知识不会填补当前系统最大的业务空白 |

**明确回答**:现在系统负责人最缺的**不是更多模型或框架知识**,而是 **Expectations / Variant Perception 这套买方研究方法论本身**——这是唯一一项"哪怕技术能力已经足够、但因为不知道该建模什么东西而完全没有实现"的能力缺口,且它恰好是买方研究区别于"财报信息整理工具"的核心分界线。第二优先是 Buy-side Research Process 的实操理解(Thesis/Catalyst/Kill Condition 这套语言体系),第三是 Point-in-Time 数据工程这项相对陌生的技术技能。

---

## 二十七、Recommended Reading

**Buy-side / Expectations**(对应第一优先能力缺口):
- 《Expectations Investing: Reading Stock Prices for Better Returns》,Michael J. Mauboussin & Alfred Rappaport,2021 修订版,Columbia Business School Publishing——补的能力:reverse DCF、市场隐含预期读取、variant perception 的严谨定义
- expectationsinvesting.com 官方网站的免费教程与电子表格——补的能力:reverse DCF 的具体实现步骤

**Financial Modeling**:
- Damodaran(纽约大学 Stern)公开的估值课程材料——补的能力:driver-based forecasting、增长/再投资/ROIC 一致性检验的具体方法

**Point-in-Time Data**:
- 数据库领域 bitemporal 建模经典文献——补的能力:valid time / transaction time 的严谨区分与实现
- SEC EDGAR filing acceptance timestamp 机制的官方文档——补的能力:理解真实监管数据体系如何记录"何时可得"

**Evaluation**:
- 此前两份报告中已详述的 FinanceBench/TAT-QA/ConvFinQA/FinBen 方法论,以及 RAGTruth/FActScore 系列的引用忠实性评测方法论——补的能力:Golden Set 设计的方法论参照,但强调需在中文场景独立复现(第十九节)

**本节明确标注**:每条推荐材料对应第二十六节表格中的具体能力缺口,不做泛泛的"论文清单"堆砌。

---

## 二十八、Final Buy-side Research Architecture

```
SOURCE UNIVERSE
   (公司公告、财报、电话会、卖方研报、行业数据、新闻)
        ↓
POINT-IN-TIME EVIDENCE LEDGER
   (EvidenceRefV2:一手/二手/推导分层,available_at 硬约束)
        ↓
FACT + ENTITY + SECURITY MASTER
   (FactVersion 版本化,Splink 驱动的法律主体解析)
        ↓
OPERATING DRIVER MODEL
   (Revenue → Volume/Price/Mix/FX,Margin → 成本结构,Capital → ROIC)
        ↓
FINANCIAL MODEL
   (纯确定性代码:三表联动、EPS/FCF/ROIC,Calculation Lineage 全程可追溯)
        ↓
EXPECTATIONS ENGINE  ←→  MARKET-IMPLIED EXPECTATIONS(reverse DCF)
   (Actual / Guidance / Consensus / Internal 四类并列,加 Market-Implied 第五类)
        ↓
VARIANT PERCEPTION
   (结构化到具体 driver 节点,量化 EPS/FCF/valuation impact)
        ↓
THESIS STATE
   (claim/mechanism/prove-kill conditions,版本化,状态机管理)
        ↓
CATALYST + SCENARIO + RISK
   (催化剂时间窗口、确定性情景估值、kill condition 主动追踪)
        ↓
INVESTMENT DECISION STATE
   (expected payoff、position sizing 建议,非自动执行)
        ↓
MONITORING / REVISION
   (新证据 → 状态转移分类 → 联动更新受影响的下游对象)

────────────────────────────────────────────
外围支撑层(execution/retrieval/relationship,不是核心 ontology):
  RAG(RAGFlow/LightRAG,经 benchmark)
  Graph(仅在实测证明必要后引入)
  Agent(Research/Modeling/Monitoring 三角色,职责见第十六节)
  编排(Python 状态机为主,LangGraph 视需要)

贯穿全部层级:
  Deterministic Validator(第十七节 L0-L5)
  Audit Trail(Calculation Lineage + EvidenceRef 全程可追溯)
  Golden Set(第十八节,持续评测)
────────────────────────────────────────────
```

---

## 二十九、Final Five Questions

**Q1:如果只剩 2 周,最值得做哪 5 件事?**
见第二十五节完整执行计划:① InvestmentCase 核心 Ontology + 数据库 Schema;② Point-in-Time 查询函数与对抗性测试;③ 确定性金融引擎最小集;④ ExpectationsBook + 一个真实 Variant Perception 案例;⑤ Golden Set 前 20 条(聚焦 look-ahead/thesis impact/abstention)。

**Q2:哪 5 个东西现在坚决不要做?**
① 接入 Microsoft GraphRAG(已确认维护模式,不建议投入);② 在没有实测的前提下接入 Neo4j 或 LangGraph;③ 给主观风险判断输出未经校准的精确数值(如 0.72 分);④ 把"未查到"处理成"确认不存在";⑤ 让 LLM 直接计算任何最终呈现的财务数字而不经确定性引擎复算。

**Q3:整个项目最大的 technical risk 是什么?**
**Point-in-Time 架构缺失**。这不是"锦上添花"的功能,而是整个系统可信度的地基——如果历史时点的结论会泄漏未来信息,那么任何"这套方法论经过历史验证"的说法都站不住脚,项目的全部技术投入(无论 RAG 多精细、Agent 多智能)都建立在一个无法验证的基础之上。

**Q4:整个项目最大的 investment-research risk 是什么?**
**Expectations / Variant Perception 能力的缺失**,导致系统本质上停留在"信息整理与总结"层面,无法产出"我们与市场的判断有何不同、差异从哪来、值多少钱"这一买方研究最核心的产出物。没有这层能力,系统即使技术再完善,业务价值上也只是一个更高级的资料检索工具,而非投研系统。

**Q5:什么能力最可能让这个项目从"金融 Agent Demo"变成"像真正买方内部研究平台"?**
**维护一条从 Evidence 到 Investment Action 的、point-in-time 正确、可版本化、可追溯的完整状态链**(第一节结论 1、第二十八节架构图)。这条链一旦建立,LLM、RAG、Graph、Agent 框架都变成可以替换的 infrastructure;这条链如果没有建立,再复杂的 Multi-Agent 系统也只是一个会读金融资料、会调用工具的聊天机器人——这是贯穿本报告全部 29 节的最高判断标准。

---

*本报告与此前两份(《中国大模型幻觉表现与金融领域前沿治理方法研究》《金融研究智能体文献综述与技术调研报告》)构成同一项目的第三份技术文档。前两份分别聚焦"幻觉治理工程方案"与"能力现状文献地图",本报告聚焦"买方业务导向的系统本体重构与工程路线图"。三者应合并阅读,但本报告的 Ontology 设计与 P0/P1/P2 优先级判断,应作为项目技术决策的最终依据——因为只有本报告显式回答了"这项技术到底改善了哪一个真实投资研究决策"这一问题。*
