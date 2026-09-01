"""Single composition root for CLI and Streamlit agent runs."""

from config import settings

from agent.default_tools import build_default_registry
from agent.planners import DeepSeekPlanner, OfflineDemoPlanner
from agent.research_agent import ResearchAgent
from agent.skill_loader import load_skills


SKILL_NAMES = [
    "research-planner",
    "dcf-valuation",
    "evidence-verifier",
    "memo-composer",
]


def build_research_agent() -> ResearchAgent:
    loaded_skills = load_skills(settings.BASE_DIR / "skills", SKILL_NAMES)
    planner = DeepSeekPlanner() if settings.has_llm() else OfflineDemoPlanner()
    return ResearchAgent(
        planner=planner,
        tools=build_default_registry(
            settings.OUTPUT_DIR,
            data_dir=settings.DATA_DIR,
        ),
        runs_dir=settings.LOGS_DIR / "runs",
        skills=loaded_skills,
    )
