# 第三方组件与参考

| 名称 | 版本/来源 | 许可证 | 本项目使用范围 |
|---|---|---|---|
| LangGraph | `>=1.2,<1.3` | MIT | 有界智能体状态图与节点路由 |
| Pydantic | `>=2.9,<3` | MIT | Task、Plan、Tool、Evidence、RunResult 数据契约 |
| Anthropic financial-services | https://github.com/anthropics/financial-services | Apache-2.0 | 仅参考金融 Skill 的证据纪律、交接 schema 与允许列表思想；未复制其编排脚本或 Skill 正文 |
| 中债国债收益率曲线 | https://yield.chinabond.com.cn/ | 公开数据页面 | DCF 无风险利率的预采集市场数据快照；记录日期和原始链接 |
| Aswath Damodaran Data | https://pages.stern.nyu.edu/~adamodar/ | 作者公开数据及其使用说明 | DCF 中国 ERP 与行业 Beta 参考；仅保存必要参数、来源和截至日期，不再分发原始工作簿 |

其余运行依赖及精确版本见 `requirements.lock`，开发与审计依赖见 `requirements-dev.lock`。第三方参考不会被描述为本团队自主研发成果；本项目的领域契约、工具适配、证据核验器、运行存储和前端实现均位于本仓库。
