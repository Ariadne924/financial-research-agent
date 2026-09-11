"""Independent entailment gate for analytical claims.

The gate receives only the atomic claim and its cited, full evidence/fact records.
It never sees or edits the solver's hidden reasoning.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Protocol

from agent.fact_ledger import FactRecord
from agent.schemas import Claim, EntailmentVerdict, Evidence, ModelCallRecord
from tools import llm_client


class EntailmentGate(Protocol):
    def check(
        self,
        claim: Claim,
        evidence: list[Evidence],
        facts: list[FactRecord],
    ) -> EntailmentVerdict: ...


class DeepSeekEntailmentGate:
    """Use a separately configured model role to verify cited support."""

    prompt_version = "entailment-gate-v1"

    def __init__(self, *, model: str | None = None) -> None:
        self.model = model or llm_client.settings.MODEL_VERIFIER
        self.model_calls: list[ModelCallRecord] = []

    def check(
        self,
        claim: Claim,
        evidence: list[Evidence],
        facts: list[FactRecord],
    ) -> EntailmentVerdict:
        system = (
            "你是独立的金融事实蕴含复核器。只判断候选结论能否由给定事实与原文证据直接支持，"
            "不得补充常识、猜测、计算或改写事实。entailed 表示支持充分；contradicted 表示证据"
            "与结论冲突；insufficient 表示证据不足或推理跨度过大。只返回 JSON："
            '{"status":"entailed|contradicted|insufficient","reason":"简短理由"}。'
            "不要输出思维链。"
        )
        payload = json.dumps(
            {
                "prompt_version": self.prompt_version,
                "claim": claim.model_dump(mode="json"),
                "facts": [item.model_dump(mode="json") for item in facts],
                "evidence": [item.model_dump(mode="json") for item in evidence],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        request_hash = hashlib.sha256(
            json.dumps(
                {"system": system, "payload": payload},
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        started = time.perf_counter()
        try:
            raw = llm_client.chat_json(
                system,
                payload,
                model=self.model,
                timeout=llm_client.settings.LLM_DECISION_TIMEOUT,
                max_retries=llm_client.settings.LLM_DECISION_MAX_RETRIES,
            )
        except Exception as exc:
            self.model_calls.append(
                ModelCallRecord(
                    stage="entailment",
                    model=self.model,
                    prompt_sha256=request_hash,
                    duration_ms=round((time.perf_counter() - started) * 1000),
                    status="failed",
                    error=f"{type(exc).__name__}: {exc}",
                    prompt_version=self.prompt_version,
                )
            )
            raise
        if not isinstance(raw, dict):
            raise ValueError("entailment verifier must return a JSON object")
        verdict = EntailmentVerdict(
            claim_id=claim.id,
            status=raw.get("status"),
            evidence_ids=claim.evidence_ids,
            reason=str(raw.get("reason", "")).strip() or "复核器未提供理由。",
            verifier=self.model,
            prompt_version=self.prompt_version,
        )
        response_text = json.dumps(raw, ensure_ascii=False, sort_keys=True)
        self.model_calls.append(
            ModelCallRecord(
                stage="entailment",
                model=self.model,
                prompt_sha256=request_hash,
                response_sha256=hashlib.sha256(response_text.encode("utf-8")).hexdigest(),
                duration_ms=round((time.perf_counter() - started) * 1000),
                status="success",
                prompt_version=self.prompt_version,
            )
        )
        return verdict


__all__ = ["DeepSeekEntailmentGate", "EntailmentGate", "EntailmentVerdict"]
