"""View model that turns replayable agent events into live UI state."""

from __future__ import annotations

from dataclasses import dataclass, field

from agent.schemas import RunEvent


@dataclass
class AgentRunState:
    percent: int = 0
    label: str = "准备运行"
    phase: str = "准备"
    tools: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    timeline: list[str] = field(default_factory=list)


class AgentRunPresenter:
    """Accumulate events into progress, tool-call and data-source views."""

    _PROGRESS = {
        "run_started": (5, "理解研究问题"),
        "route": (15, "识别任务领域"),
        "plan": (30, "生成下一步计划"),
        "tool_call": (45, "调用白名单工具"),
        "tool_result": (65, "读取并整理数据"),
        "verification": (85, "核验证据与结论"),
        "benchmark": (90, "检查基本面覆盖"),
        "error": (90, "运行遇到问题"),
        "run_finished": (100, "运行结束"),
    }

    def __init__(self) -> None:
        self.state = AgentRunState()

    def observe(self, event: RunEvent) -> AgentRunState:
        target, label = self._PROGRESS[event.kind]
        self.state.percent = max(self.state.percent, target)
        self.state.label = label
        self.state.phase = event.stage
        self.state.timeline.append(f"{label} · {event.status}")
        if event.kind == "tool_call":
            self.state.tools.append(
                {
                    "步骤": event.stage,
                    "工具": event.detail.get("tool", "—"),
                    "用途": event.detail.get("purpose", "执行研究步骤"),
                    "状态": "running",
                    "耗时(ms)": 0,
                    "证据": 0,
                }
            )
        elif event.kind == "tool_result":
            evidence = event.detail.get("evidence", [])
            row = next(
                (item for item in reversed(self.state.tools) if item["步骤"] == event.stage),
                None,
            )
            if row is None:
                row = {
                    "步骤": event.stage,
                    "工具": event.detail.get("tool", "—"),
                    "用途": "执行研究步骤",
                }
                self.state.tools.append(row)
            row.update(
                {
                    "状态": event.status,
                    "耗时(ms)": event.detail.get("duration_ms", 0),
                    "证据": len(evidence),
                }
            )
            for item in evidence:
                self.state.sources.append(
                    {
                        "证据编号": item.get("id", "—"),
                        "数据来源": item.get("source", "—"),
                        "定位": item.get("locator", "—"),
                    }
                )
        return self.state
