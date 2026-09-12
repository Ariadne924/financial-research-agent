"""Single composition root for CLI and Streamlit agent runs."""

from agent.default_tools import build_default_registry
from agent.entailment import DeepSeekEntailmentGate
from agent.evidence_verifier import EvidenceVerifier
from agent.fundamental_benchmark import FundamentalBenchmark
from agent.orchestrator.planner import OrchestratorPlanner
from agent.planners import DeepSeekPlanner, OfflineDemoPlanner
from agent.research_agent import ResearchAgent
from agent.skill_loader import load_skills
from config import settings
from tools.corpus_registry import CorpusRegistry

SKILL_NAMES = [
    "research-planner",
    "dcf-valuation",
    "evidence-verifier",
    "memo-composer",
]


def build_research_agent() -> ResearchAgent:
    loaded_skills = load_skills(settings.BASE_DIR / "skills", SKILL_NAMES)
    planner = DeepSeekPlanner() if settings.has_llm() else OfflineDemoPlanner()
    registry = build_default_registry(
        settings.OUTPUT_DIR,
        data_dir=settings.DATA_DIR,
    )
    available_tools = [item["name"] for item in registry.descriptions()]
    # Routing is harness-owned and deterministic. A second, unlogged model call
    # before the agent loop added latency and another avoidable failure point.
    issuer_registry = CorpusRegistry.load_optional(settings.DATA_DIR)
    orchestrator = OrchestratorPlanner(available_tools, issuer_registry=issuer_registry)
    return ResearchAgent(
        planner=planner,
        tools=registry,
        runs_dir=settings.LOGS_DIR / "runs",
        verifier=EvidenceVerifier(
            require_fact_ledger=True,
            entailment_gate=(DeepSeekEntailmentGate() if settings.has_llm() else None),
            require_entailment=True,
        ),
        skills=loaded_skills,
        orchestrator=orchestrator,
        benchmark=FundamentalBenchmark(),
    )
