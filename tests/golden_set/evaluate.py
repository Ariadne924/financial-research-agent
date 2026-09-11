"""End-to-end Golden Set evaluation through real project seams."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from agent.agent_protocol import AgentResult, CalculationRef, EvidenceRef
from agent.calc_tools import (
    apply_valuation_multiple,
    gross_margin,
    per_share_value,
    sum_financial_values,
    weighted_average_cost_of_capital,
    year_over_year_growth,
)
from agent.orchestrator.planner import (
    OrchestratorPlanner,
    ToolAttempt,
    evaluate_routing,
)
from agent.schemas import ToolCall
from agent.tool_registry import ToolRegistry
from agent.validator_agent import RevisionProposal, ValidatorAgent
from agent.valuation.sensitivity import generate_dcf_sensitivity


class GoldenRunRecord(BaseModel):
    case_id: str
    question: str
    domain: str
    tool_chain: list[str]
    initial_passed: bool
    final_passed: bool
    revision_rounds: int
    initial_issue_codes: list[str]
    final_issue_codes: list[str]
    final_status: str


class GoldenEvaluation(BaseModel):
    total_questions: int
    format_success_rate: float
    route_accuracy: float
    initial_pass_rate: float
    final_pass_rate: float
    average_revision_rounds: float
    explicit_gap_rate: float
    matrix_accuracy: float
    runs: list[GoldenRunRecord] = Field(default_factory=list)


def _tool_executor(
    registry: ToolRegistry,
    outputs: dict[str, dict],
) -> Callable[[str, dict], ToolAttempt]:
    def execute(tool: str, arguments: dict) -> ToolAttempt:
        result = registry.execute(
            ToolCall(step_id=f"eval-{len(outputs) + 1}", tool=tool, arguments=arguments)
        )
        if result.status == "success":
            outputs[tool] = result.output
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


def _fact_calculation(path: str, value: float) -> CalculationRef:
    result = sum_financial_values([value])
    return CalculationRef(
        calculation_id=f"extract-{path}",
        function="agent.calc_tools.sum_financial_values",
        inputs={"values": [value]},
        answer_path=path,
        result=result,
    )


def _growth_calculation(path: str, current: float, previous: float) -> CalculationRef:
    decimal_rate = year_over_year_growth(current, previous)
    result = apply_valuation_multiple(decimal_rate, 100.0)
    return CalculationRef(
        calculation_id=f"yoy-{path}",
        function="agent.calc_tools.apply_valuation_multiple",
        inputs={"metric": decimal_rate, "multiple": 100.0},
        answer_path=path,
        result=result,
    )


def _financial_result(task, output: dict, evidence: list[EvidenceRef]) -> AgentResult:
    fields = output["headline_fields"]
    answer: dict[str, object] = {}
    calculations: list[CalculationRef] = []
    fact_map = {
        "revenue": "revenue",
        "net_profit_parent": "net_profit_attr",
        "net_profit_deducted": "net_profit_deducted",
        "operating_cash_flow": "op_cash_flow",
    }
    for answer_path, source_field in fact_map.items():
        value = float(fields[source_field]["value"])
        answer[answer_path] = value
        calculations.append(_fact_calculation(answer_path, value))
        yoy_path = f"{answer_path}_yoy_pct"
        growth = _growth_calculation(
            yoy_path,
            value,
            float(fields[source_field]["prev"]),
        )
        answer[yoy_path] = growth.result
        calculations.append(growth)

    industry_rows = [item for item in output["gross_margins"] if item.get("type") == "industry"]
    revenue = sum_financial_values([float(item["revenue"]) for item in industry_rows])
    cost = sum_financial_values([float(item["cost"]) for item in industry_rows])
    margin_decimal = gross_margin(revenue, cost)
    margin_pct = apply_valuation_multiple(margin_decimal, 100.0)
    answer["gross_margin_pct"] = margin_pct
    calculations.append(
        CalculationRef(
            calculation_id="gross-margin-pct",
            function="agent.calc_tools.apply_valuation_multiple",
            inputs={"metric": margin_decimal, "multiple": 100.0},
            answer_path="gross_margin_pct",
            result=margin_pct,
        )
    )
    return AgentResult(
        task_id=task.task_id,
        agent_name="financial_analysis_agent",
        answer=answer,
        evidence_used=evidence,
        calculations=calculations,
        narrative="财报事实经确定性同比与毛利率函数复算。",
    )


def _dcf_result(task, output: dict, evidence: list[EvidenceRef]) -> AgentResult:
    wacc_payload = output["wacc"]
    inputs = wacc_payload["inputs"]
    wacc = weighted_average_cost_of_capital(
        risk_free_rate=inputs["risk_free_rate"]["value"],
        beta=inputs["beta"]["value"],
        equity_risk_premium=inputs["equity_risk_premium"]["value"],
        pre_tax_cost_of_debt=inputs["pretax_cost_of_debt"]["value"],
        tax_rate=inputs["tax_rate"]["value"],
        equity_weight=wacc_payload["equity_weight"],
        debt_weight=wacc_payload["debt_weight"],
    )
    base = output["scenarios"]["base"]
    bridge = base["bridge"]
    base_value = per_share_value(bridge["equity_value_100m"], bridge["diluted_shares_100m"])
    terminal_fcff = sum_financial_values([base["terminal"]["terminal_fcff"]])
    terminal_growth = float(base["terminal_growth"])
    sensitivity = generate_dcf_sensitivity(
        cash_flows=[float(item["fcff"]) for item in base["schedule"]],
        terminal_cash_flow=terminal_fcff,
        base_wacc=wacc,
        base_terminal_growth=terminal_growth,
        cash=bridge["cash_100m"],
        debt=bridge["debt_100m"],
        shares=bridge["diluted_shares_100m"],
    )
    answer = {
        "wacc": wacc,
        "terminal_growth": str(terminal_growth),
        "base_value_per_share": base_value,
        "terminal_fcff_100m": terminal_fcff,
        "matrix": [[str(value) for value in row.values] for row in sensitivity.matrix.rows],
        "assumptions": {
            "wacc": {"source": "WACC来源账本"},
            "terminal_growth": {"source": "显式永续增长假设"},
            "operating_forecast": {"historical_basis": "2023-2025年受控财报"},
        },
    }
    calculations = [
        CalculationRef(
            calculation_id="dcf-wacc",
            function="agent.calc_tools.weighted_average_cost_of_capital",
            inputs={
                "risk_free_rate": inputs["risk_free_rate"]["value"],
                "beta": inputs["beta"]["value"],
                "equity_risk_premium": inputs["equity_risk_premium"]["value"],
                "pre_tax_cost_of_debt": inputs["pretax_cost_of_debt"]["value"],
                "tax_rate": inputs["tax_rate"]["value"],
                "equity_weight": wacc_payload["equity_weight"],
                "debt_weight": wacc_payload["debt_weight"],
            },
            answer_path="wacc",
            result=wacc,
        ),
        CalculationRef(
            calculation_id="dcf-base-value",
            function="agent.calc_tools.per_share_value",
            inputs={
                "amount": bridge["equity_value_100m"],
                "shares": bridge["diluted_shares_100m"],
            },
            answer_path="base_value_per_share",
            result=base_value,
        ),
        _fact_calculation("terminal_fcff_100m", terminal_fcff),
    ]
    return AgentResult(
        task_id=task.task_id,
        agent_name="dcf_agent",
        answer=answer,
        evidence_used=evidence,
        calculations=calculations,
        narrative="DCF和敏感性矩阵由确定性财务函数生成。",
    )


def _corrected_result(case, task, outputs, evidence) -> AgentResult:
    if case.category == "financial_extraction":
        return _financial_result(task, outputs["read_research_snapshot"], evidence)
    return _dcf_result(task, outputs["read_dcf"], evidence)


def run_golden_evaluation(golden_set, registry: ToolRegistry) -> GoldenEvaluation:
    """Run every paraphrase through routing, tools, optimization, and validation."""
    available_tools = [item["name"] for item in registry.descriptions()]
    planner = OrchestratorPlanner(available_tools)
    routing = evaluate_routing(planner, golden_set)
    validator = ValidatorAgent(max_revision_rounds=2)
    runs: list[GoldenRunRecord] = []
    matrix_checks: list[bool] = []

    for case in golden_set.cases:
        for question in case.question_variants:
            planned = planner.plan_question(question)
            task = planned.task.model_copy(
                update={
                    "constraints": {
                        **planned.task.constraints,
                        "expected_values": case.expected.values,
                        "tolerance": case.expected.tolerance,
                    }
                }
            )
            outputs: dict[str, dict] = {}
            collected: list[EvidenceRef] = []
            tool_chain: list[str] = []
            execute = _tool_executor(registry, outputs)
            for _step in range(5):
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
                        planned, successful[-1].tool, successful[-1].evidence
                    )
                )

            summary = "；".join(str(item.get("summary", "")) for item in outputs.values())
            initial = AgentResult(
                task_id=task.task_id,
                agent_name=task.target_agent,
                answer={"summary": summary},
                evidence_used=collected,
                narrative=summary,
            )

            def revise(
                _result,
                issues,
                round_number,
                *,
                golden_case=case,
                agent_task=task,
                tool_outputs=outputs,
                evidence_refs=collected,
            ):
                corrected = _corrected_result(
                    golden_case,
                    agent_task,
                    tool_outputs,
                    evidence_refs,
                )
                return RevisionProposal(
                    result=corrected,
                    changes=[f"修正 {issue.code}" for issue in issues],
                    reason=f"第{round_number}轮按Golden Set字段契约补齐确定性结果",
                )

            outcome = validator.evaluate_and_optimize(task, initial, revise)
            if case.category == "dcf_sensitivity":
                actual_matrix = outcome.result.answer.get("matrix", [])
                matrix_checks.append(
                    len(actual_matrix) == 5
                    and all(len(row) == 5 for row in actual_matrix)
                    and all(
                        abs(float(actual_matrix[row][column]) - case.expected.matrix[row][column])
                        <= case.expected.tolerance
                        for row in range(5)
                        for column in range(5)
                    )
                )
            runs.append(
                GoldenRunRecord(
                    case_id=case.id,
                    question=question,
                    domain=planned.domain.value,
                    tool_chain=tool_chain,
                    initial_passed=outcome.initial_report.passed,
                    final_passed=outcome.final_report.passed,
                    revision_rounds=len(outcome.rounds),
                    initial_issue_codes=sorted(
                        {item.code for item in outcome.initial_report.issues}
                    ),
                    final_issue_codes=sorted({item.code for item in outcome.final_report.issues}),
                    final_status=outcome.status,
                )
            )

    gap_planner = OrchestratorPlanner(available_tools=[])
    gap_plan = gap_planner.plan_question("云南锗业2025年营收同比是多少？")
    gap_action = gap_planner.next_action(gap_plan, [])
    explicit_gap_rate = float(
        gap_action.kind == "partial"
        and "缺少" in gap_action.message
        and "无法完成" in gap_action.message
    )
    count = len(runs)
    return GoldenEvaluation(
        total_questions=count,
        format_success_rate=routing.format_success_rate,
        route_accuracy=routing.route_accuracy,
        initial_pass_rate=(sum(item.initial_passed for item in runs) / count),
        final_pass_rate=(sum(item.final_passed for item in runs) / count),
        average_revision_rounds=(sum(item.revision_rounds for item in runs) / count),
        explicit_gap_rate=explicit_gap_rate,
        matrix_accuracy=(sum(matrix_checks) / len(matrix_checks) if matrix_checks else 1.0),
        runs=runs,
    )
