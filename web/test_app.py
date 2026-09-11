"""AppTest：无头执行 web/app.py，捕获渲染期异常。
运行：python web/test_app.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DEEPSEEK_API_KEY"] = ""

from streamlit.testing.v1 import AppTest


def main():
    at = AppTest.from_file(str(Path(__file__).resolve().parent / "app.py"))
    at.run(timeout=30)
    if at.exception:
        print("!!! App 存在异常:")
        for e in at.exception:
            print(f"  - {e.value}")
        return 1
    # 基础断言：页面元素存在
    titles = [t.value for t in at.title]
    sliders = len(at.slider)
    metrics = len(at.metric)
    radios = len(at.radio)
    dfs = len(at.dataframe)
    tabs = [t.label for t in at.tabs]
    print(f"标题: {titles}")
    print(f"滑块: {sliders} | 指标卡: {metrics} | 单选: {radios} | 表格: {dfs}")
    print(f"页签: {tabs}")
    rendered_text = "\n".join(m.value for m in at.markdown)
    if "云南锗业研究工作台" not in rendered_text:
        print("!!! 未找到研究工作台标题")
        return 1
    if "FCFF DCF" not in rendered_text:
        print("!!! DCF 估值模块未渲染")
        return 1
    if tabs != ["开始研究", "研究结论", "深度分析", "证据与审计"]:
        print("!!! 页签信息架构不符合预期")
        return 1
    # 备忘录内容应已加载（st.markdown 渲染 memo.md）
    md = rendered_text
    if "买方投资备忘录" not in md:
        print("!!! 备忘录页签内容未加载")
        return 1
    subheaders = {item.value for item in at.subheader}
    if not {
        "结论证据工作区",
        "可信证据编译",
        "证据驱动的关系与风险传导",
        "模型与预测",
    }.issubset(subheaders):
        print("!!! 产业链或结论证据工作区未渲染")
        return 1
    if len(at.selectbox) < 2:
        print("!!! 图谱聚焦或结论证据选择器缺失")
        return 1
    period_basis = next((item for item in at.segmented_control if item.label == "比较口径"), None)
    if period_basis is None:
        print("!!! 缺少季度/半年度比较口径切换")
        return 1
    if "年度" not in period_basis.options:
        print("!!! 同口径财务比较尚未接入年度报告")
        return 1
    if "现金流质量" not in rendered_text:
        print("!!! 财务期间视图未展示 Cash Flow 质量模块")
        return 1
    dataframe_text = "\n".join(
        item.value.to_string() for item in at.dataframe if hasattr(item.value, "to_string")
    )
    required_model_metrics = {"折旧摊销", "营运资本变化", "净债务", "资本回报率（ROCE）"}
    if not all(metric in dataframe_text for metric in required_model_metrics):
        print("!!! 五期模型概览未展示完整 Cash Flow 与资本效率指标")
        return 1
    # 交互：无 API key 时也必须以明确标记的确定性模式跑通智能体闭环。
    agent_button = next(item for item in at.button if item.label == "开始研究")
    agent_button.click().run(timeout=30)
    if at.exception:
        print("!!! 离线智能体运行异常")
        return 1
    agent_subheaders = {item.value for item in at.subheader}
    metric_values = {item.value for item in at.metric}
    if (
        not {"核心结论", "关键证据", "主要风险", "数据图"}.issubset(agent_subheaders)
        or "deterministic_demo" not in metric_values
    ):
        print("!!! 结论优先视图或离线模式标记未渲染")
        print("错误组件:", [item.value for item in at.error])
        print("警告组件:", [item.value for item in at.warning])
        print("指标值:", sorted(metric_values))
        return 1
    print("离线智能体结论、证据、可视化与折叠审计区正常")
    # 交互：切到带 PDF 来源的“订单承接”结论并渲染真实原页。
    conclusion = next(item for item in at.selectbox if item.label == "研究结论")
    conclusion.set_value(conclusion.options[6]).run(timeout=30)
    evidence_buttons = [item for item in at.button if item.label.startswith("查看原始第")]
    if at.exception or not evidence_buttons:
        print("!!! PDF 结论未提供原页查看按钮")
        return 1
    evidence_buttons[0].click().run(timeout=30)
    if at.exception or not at.image:
        print("!!! PDF 原始证据页未成功渲染")
        return 1
    print("结论证据切换与 PDF 原页渲染正常")
    # 交互：滑动年份到 2021
    at.slider[0].set_value(2021).run(timeout=30)
    if at.exception:
        print("!!! 切到 2021 后异常:")
        for e in at.exception:
            print(f"  - {e.value}")
        return 1
    print("年份滑块切到 2021 正常")
    print("\nPASS: web/app.py 无异常渲染")
    return 0


if __name__ == "__main__":
    sys.exit(main())
