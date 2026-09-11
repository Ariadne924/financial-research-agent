"""The composition root does not make an unlogged model call before routing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.factory import build_research_agent
from agent.schemas import AgentDecision, ResearchTask


class AgentFactoryTests(unittest.TestCase):
    def test_llm_mode_routes_locally_before_the_logged_agent_loop(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("agent.factory.settings.has_llm", return_value=True),
            patch("agent.factory.settings.LOGS_DIR", Path(tmp)),
            patch("agent.factory.load_skills", return_value=[]),
            patch(
                "agent.orchestrator.planner.DeepSeekQuestionParser.__call__",
                side_effect=AssertionError("unlogged parser call"),
            ) as parser_call,
        ):
            agent = build_research_agent()
            agent.planner.decide = lambda *_args, **_kwargs: AgentDecision(
                kind="final",
                purpose="本测试只验证本地路由",
                claims=[],
            )
            result = agent.run(ResearchTask(question="券商评级是否存在来源风险？"))

        parser_call.assert_not_called()
        self.assertNotEqual(result.stop_reason, "model_connection_error")
        self.assertEqual(result.events[1].detail["domain"], "risk")


if __name__ == "__main__":
    unittest.main()
