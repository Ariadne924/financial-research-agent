"""Allowlisted, typed execution boundary for every agent tool call."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from agent.schemas import Evidence, ToolCall, ToolResult


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel] | None = None
    risk_class: Literal["low", "medium", "high"] = "low"


ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


class ToolRegistry:
    """The only route from an agent plan to executable project code."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.name in self._tools:
            raise ValueError(f"工具已注册：{spec.name}")
        self._tools[spec.name] = (spec, handler)

    def descriptions(
        self,
        visible_names: list[str] | None = None,
    ) -> list[dict[str, str]]:
        allowed = None if visible_names is None else set(visible_names)
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "risk_class": spec.risk_class,
            }
            for spec, _handler in self._tools.values()
            if allowed is None or spec.name in allowed
        ]

    def execute(self, call: ToolCall, *, approved: bool = False) -> ToolResult:
        started = time.perf_counter()
        registered = self._tools.get(call.tool)
        if registered is None:
            return self._result(call, "rejected", started, error=f"工具未在允许列表：{call.tool}")
        spec, handler = registered
        if spec.risk_class == "high" and not approved:
            return self._result(
                call,
                "rejected",
                started,
                error=f"高风险工具需要人工批准：{call.tool}",
            )
        try:
            arguments = call.arguments
            if spec.input_model is not None:
                arguments = spec.input_model.model_validate(arguments).model_dump()
            raw = handler(arguments)
            evidence = [Evidence.model_validate(item) for item in raw.get("evidence", [])]
            return self._result(
                call,
                "success",
                started,
                output=raw.get("output", {}),
                evidence=evidence,
            )
        except ValidationError as exc:
            return self._result(call, "rejected", started, error=f"工具参数不符合契约：{exc}")
        except Exception as exc:  # tools fail as data; the graph decides whether to continue
            return self._result(call, "failed", started, error=f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _result(call, status, started, output=None, evidence=None, error=None):
        return ToolResult(
            step_id=call.step_id,
            tool=call.tool,
            status=status,
            output=output or {},
            evidence=evidence or [],
            error=error,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
