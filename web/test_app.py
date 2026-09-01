# -*- coding: utf-8 -*-
"""AppTest：无头执行 web/app.py，捕获渲染期异常。
运行：python web/test_app.py
"""

import sys
import os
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
    if tabs != ["智能体任务", "决策总览", "业务与产业链", "模型与预测", "自主估值", "股东与质押风险", "权威媒体", "投资备忘录", "结论证据", "运行证据"]:
        print("!!! 页签信息架构不符合预期")
        return 1
    # 备忘录内容应已加载（st.markdown 渲染 memo.md）
    md = rendered_text
    if "买方投资备忘录" not in md:
        print("!!! 备忘录页签内容未加载")
        return 1
    subheaders = {item.value for item in at.subheader}
    if not {"结论证据工作区", "证据驱动的产业链传导", "模型与预测"}.issubset(subheaders):
        print("!!! 产业链或结论证据工作区未渲染")
        return 1
    if len(at.selectbox) < 2:
        print("!!! 图谱聚焦或结论证据选择器缺失")
        return 1
    # 交互：无 API key 时也必须以明确标记的确定性模式跑通智能体闭环。
    agent_button = next(item for item in at.button if item.label == "开始研究")
    agent_button.click().run(timeout=30)
    if at.exception:
        print("!!! 离线智能体运行异常")
        return 1
    agent_text = "\n".join(item.value for item in at.markdown)
    metric_values = {item.value for item in at.metric}
    if "执行计划" not in agent_text or "deterministic_demo" not in metric_values:
        print("!!! 智能体计划或离线模式标记未渲染")
        print("错误组件:", [item.value for item in at.error])
        print("警告组件:", [item.value for item in at.warning])
        print("指标值:", sorted(metric_values))
        return 1
    print("离线智能体计划、工具、核验与 manifest 正常")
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
