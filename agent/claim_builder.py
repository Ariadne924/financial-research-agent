"""Deterministic adapters from verified tool output to candidate claims."""

from agent.schemas import Claim, ToolResult


def claims_from_tool_summaries(
    tool_results: list[ToolResult],
    *,
    id_prefix: str,
) -> list[Claim]:
    """Build auditable candidates without inventing facts or references."""
    claims = []
    for result in tool_results:
        if result.status != "success" or not result.evidence:
            continue
        summary = result.output.get("summary")
        if not summary:
            continue
        kind = result.output.get("summary_kind", "fact")
        if kind not in {"fact", "inference", "opinion"}:
            kind = "fact"
        matching_fact = next((item for item in result.facts if item.text == str(summary)), None)
        evidence_ids = (
            list(matching_fact.evidence_ids)
            if matching_fact is not None
            else [item.id for item in result.evidence]
        )
        claims.append(
            Claim(
                id=f"{id_prefix}-{len(claims) + 1}",
                text=str(summary),
                kind=kind,
                evidence_ids=evidence_ids,
                fact_ids=([matching_fact.fact_id] if matching_fact is not None else []),
                falsifier=result.output.get("summary_falsifier"),
            )
        )
    return claims
