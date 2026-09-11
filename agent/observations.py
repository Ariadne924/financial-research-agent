"""Compact tool outputs into bounded observations for model decisions."""

from __future__ import annotations

from typing import Any

from agent.schemas import ToolResult


def _compact(value: Any, *, depth: int = 0) -> Any:
    """Return a deterministic, size-bounded representation of nested data."""
    if depth >= 3:
        return "<omitted>"
    if isinstance(value, dict):
        preferred = (
            "summary",
            "year",
            "status",
            "enterprise_value",
            "equity_value",
            "value_per_share",
            "wacc",
            "terminal_growth_rate",
        )
        keys = [key for key in preferred if key in value]
        keys.extend(key for key in value if key not in keys)
        return {key: _compact(value[key], depth=depth + 1) for key in keys[:12]}
    if isinstance(value, list):
        return [_compact(item, depth=depth + 1) for item in value[:8]]
    if isinstance(value, str) and len(value) > 360:
        return value[:357] + "..."
    return value


def compact_tool_observation(result: ToolResult) -> dict[str, Any]:
    """Build the bounded observation sent to the planner.

    Full tool outputs remain in the run manifest.  The model receives only a
    compact summary plus evidence identifiers and locators, which prevents a
    large matrix or document payload from crowding out the decision contract.
    """
    return {
        "step_id": result.step_id,
        "tool": result.tool,
        "status": result.status,
        "output": _compact(result.output),
        "evidence": [
            {
                "id": item.id,
                "source": item.source,
                "locator": item.locator,
                "excerpt": _compact(item.excerpt),
            }
            for item in result.evidence[:12]
        ],
        "facts": [
            {
                "fact_id": item.fact_id,
                "text": item.text,
                "evidence_ids": list(item.evidence_ids),
                "metric_id": item.metric_id,
                "period_end": item.period_end,
                "period_type": item.period_type,
                "consolidation_scope": item.consolidation_scope,
            }
            for item in result.facts[:12]
        ],
        "error": result.error,
        "duration_ms": result.duration_ms,
    }
