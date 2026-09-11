"""Offline evaluation for question-specific relationship-network execution."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field

from agent.agent_protocol import EvidenceRef
from agent.default_tools import build_default_registry
from agent.orchestrator.planner import (
    OrchestratorPlanner,
    ToolAttempt,
    evaluate_routing,
)
from agent.schemas import ToolCall
from agent.tool_registry import ToolRegistry
from tests.golden_set.schema import RelationshipGoldenSet


class RelationshipRunRecord(BaseModel):
    """Auditable result for one natural-language question variant."""

    case_id: str
    question: str
    domain: str
    tool_chain: list[str]
    edge_ids: list[str]
    evidence_ids: list[str]
    missing_edges: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    has_source_disclosure: bool = False


class RelationshipEvaluation(BaseModel):
    """Separate routing, tool, graph, and citation quality metrics."""

    total_questions: int
    format_success_rate: float
    route_accuracy: float
    paraphrase_consistency: float
    tool_chain_accuracy: float
    edge_recall: float
    evidence_recall: float
    citation_locator_rate: float
    source_disclosure_accuracy: float
    explicit_gap_rate: float
    runs: list[RelationshipRunRecord] = Field(default_factory=list)


def _tool_executor(
    registry: ToolRegistry,
    outputs: dict[str, dict],
    raw_evidence: list[dict],
) -> Callable[[str, dict], ToolAttempt]:
    def execute(tool: str, arguments: dict) -> ToolAttempt:
        result = registry.execute(
            ToolCall(
                step_id=f"relationship-eval-{len(outputs) + 1}", tool=tool, arguments=arguments
            )
        )
        if result.status == "success":
            outputs[tool] = result.output
            raw_evidence.extend(item.model_dump(mode="json") for item in result.evidence)
        return ToolAttempt(
            tool=tool,
            arguments=arguments,
            status=result.status,
            evidence=[
                EvidenceRef(
                    source_id=item.id,
                    document=item.source,
                    location=item.locator,
                    value=item.excerpt,
                )
                for item in result.evidence
            ],
            error=result.error,
        )

    return execute


def run_relationship_evaluation(
    golden_set: RelationshipGoldenSet,
    registry: ToolRegistry,
) -> RelationshipEvaluation:
    """Run every paraphrase through real routing, tools, and graph selection."""
    available_tools = [item["name"] for item in registry.descriptions()]
    planner = OrchestratorPlanner(available_tools)
    routing = evaluate_routing(planner, golden_set)
    runs: list[RelationshipRunRecord] = []
    correct_tool_chains = 0
    expected_edge_total = 0
    found_edge_total = 0
    expected_evidence_total = 0
    found_evidence_total = 0
    citation_total = 0
    located_citations = 0
    disclosure_checks: list[bool] = []

    for case in golden_set.cases:
        for question in case.question_variants:
            planned = planner.plan_question(question)
            outputs: dict[str, dict] = {}
            raw_evidence: list[dict] = []
            collected: list[EvidenceRef] = []
            tool_chain: list[str] = []
            execute = _tool_executor(registry, outputs, raw_evidence)
            for _step in range(len(planned.expected_tools) + 1):
                action = planner.next_action(planned, collected)
                if action.kind != "tool":
                    break
                execution = planner.execute_with_degradation(planned, action, execute)
                tool_chain.extend(item.tool for item in execution.attempts)
                successful = [item for item in execution.attempts if item.status == "success"]
                if not successful:
                    break
                collected.extend(
                    planner.bind_tool_evidence(
                        planned,
                        successful[-1].tool,
                        successful[-1].evidence,
                    )
                )

            network = outputs.get("read_relationship_network", {}).get("relationship_network", {})
            edge_ids = [item["id"] for item in network.get("edges", [])]
            evidence_ids = list(
                dict.fromkeys(
                    evidence_id
                    for edge in network.get("edges", [])
                    for evidence_id in edge.get("evidence_ids", [])
                )
            )
            expected_edges = set(case.expected_edges)
            actual_edges = set(edge_ids)
            expected_evidence = set(case.required_evidence_ids)
            actual_evidence = set(evidence_ids)
            expected_edge_total += len(expected_edges)
            found_edge_total += len(expected_edges.intersection(actual_edges))
            expected_evidence_total += len(expected_evidence)
            found_evidence_total += len(expected_evidence.intersection(actual_evidence))
            correct_tool_chains += tool_chain == case.expected_tools
            network_citations = [item for item in raw_evidence if item["id"] in actual_evidence]
            citation_total += len(network_citations)
            located_citations += sum(bool(item.get("locator")) for item in network_citations)
            has_disclosure = bool(network.get("source_disclosures"))
            disclosure_checks.append(has_disclosure == case.expected_source_disclosure)
            runs.append(
                RelationshipRunRecord(
                    case_id=case.id,
                    question=question,
                    domain=planned.domain.value,
                    tool_chain=tool_chain,
                    edge_ids=edge_ids,
                    evidence_ids=evidence_ids,
                    missing_edges=sorted(expected_edges - actual_edges),
                    missing_evidence=sorted(expected_evidence - actual_evidence),
                    has_source_disclosure=has_disclosure,
                )
            )

    gap_planner = OrchestratorPlanner(available_tools=[])
    gap_plan = gap_planner.plan_question("出口管制如何传导到云南锗业估值？")
    gap_action = gap_planner.next_action(gap_plan, [])
    total = len(runs)
    return RelationshipEvaluation(
        total_questions=total,
        format_success_rate=routing.format_success_rate,
        route_accuracy=routing.route_accuracy,
        paraphrase_consistency=routing.paraphrase_consistency,
        tool_chain_accuracy=correct_tool_chains / total if total else 0.0,
        edge_recall=found_edge_total / expected_edge_total if expected_edge_total else 0.0,
        evidence_recall=(
            found_evidence_total / expected_evidence_total if expected_evidence_total else 0.0
        ),
        citation_locator_rate=located_citations / citation_total if citation_total else 0.0,
        source_disclosure_accuracy=(
            sum(disclosure_checks) / len(disclosure_checks) if disclosure_checks else 0.0
        ),
        explicit_gap_rate=float(
            gap_action.kind == "partial"
            and "缺少" in gap_action.message
            and "无法完成" in gap_action.message
        ),
        runs=runs,
    )


def main() -> None:
    """Print reproducible metrics without requiring network or an LLM key."""
    root = Path(__file__).resolve().parents[2]
    golden = RelationshipGoldenSet.load(Path(__file__).with_name("relationship_network.v1.json"))
    registry = build_default_registry(root / "logs" / "output", data_dir=root / "data")
    result = run_relationship_evaluation(golden, registry)
    print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
