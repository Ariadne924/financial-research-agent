import unittest

from agent.schemas import RunEvent
from web.agent_run_view import AgentRunPresenter


class AgentRunPresenterTests(unittest.TestCase):
    def test_events_form_monotonic_progress_with_tools_and_sources(self):
        presenter = AgentRunPresenter()
        events = [
            RunEvent(kind="run_started", stage="run", status="started"),
            RunEvent(
                kind="plan",
                stage="turn-1",
                status="success",
                detail={"kind": "tool", "tool": "read_dcf", "purpose": "读取DCF"},
            ),
            RunEvent(
                kind="tool_call",
                stage="step-1",
                status="started",
                detail={"tool": "read_dcf"},
            ),
            RunEvent(
                kind="tool_result",
                stage="step-1",
                status="success",
                detail={
                    "tool": "read_dcf",
                    "duration_ms": 12,
                    "evidence": [
                        {
                            "id": "dcf-1",
                            "source": "DCF确定性模型",
                            "locator": "基准情景",
                        }
                    ],
                },
            ),
            RunEvent(kind="verification", stage="turn-2", status="success"),
            RunEvent(kind="benchmark", stage="turn-2", status="success"),
            RunEvent(kind="run_finished", stage="run", status="success"),
        ]

        progresses = [presenter.observe(event).percent for event in events]

        self.assertEqual(progresses, sorted(progresses))
        self.assertEqual(progresses[-1], 100)
        self.assertEqual(presenter.state.tools[0]["工具"], "read_dcf")
        self.assertEqual(presenter.state.sources[0]["证据编号"], "dcf-1")


if __name__ == "__main__":
    unittest.main()
