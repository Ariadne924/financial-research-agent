"""Deterministic claim/evidence gates; LLM prose cannot bypass these checks."""

from agent.entailment import EntailmentGate
from agent.fact_ledger import FactRecord
from agent.schemas import Claim, Evidence, VerificationIssue, VerificationReport


class EvidenceVerifier:
    def __init__(
        self,
        *,
        require_fact_ledger: bool = False,
        entailment_gate: EntailmentGate | None = None,
        require_entailment: bool = False,
    ) -> None:
        self.require_fact_ledger = require_fact_ledger
        self.entailment_gate = entailment_gate
        self.require_entailment = require_entailment

    def verify(
        self,
        claims: list[Claim],
        evidence: list[Evidence],
        facts: list[FactRecord] | tuple[FactRecord, ...] = (),
    ) -> VerificationReport:
        issues: list[VerificationIssue] = []
        entailment_verdicts = []
        evidence_by_id: dict[str, Evidence] = {}
        for item in evidence:
            existing = evidence_by_id.get(item.id)
            if existing is not None and existing != item:
                issues.append(
                    VerificationIssue(
                        code="evidence_id_conflict",
                        message=f"同一证据 ID 对应不同内容：{item.id}",
                    )
                )
                continue
            evidence_by_id[item.id] = item
        evidence_ids = set(evidence_by_id)
        facts_by_id: dict[str, FactRecord] = {}
        for fact in facts:
            existing = facts_by_id.get(fact.fact_id)
            if existing is not None and existing != fact:
                issues.append(
                    VerificationIssue(
                        code="fact_id_conflict",
                        message=f"同一事实 ID 对应不同内容：{fact.fact_id}",
                    )
                )
                continue
            facts_by_id[fact.fact_id] = fact
        if not claims:
            issues.append(
                VerificationIssue(
                    code="no_claims",
                    message="未形成可核验结论，不能标记为完成。",
                )
            )
        for claim in claims:
            missing = set(claim.evidence_ids) - evidence_ids
            if not claim.evidence_ids:
                issues.append(
                    VerificationIssue(
                        code=(
                            "fact_without_evidence"
                            if claim.kind == "fact"
                            else "claim_without_evidence"
                        ),
                        claim_id=claim.id,
                        message="所有候选结论必须绑定至少一条证据。",
                    )
                )
            if missing:
                issues.append(
                    VerificationIssue(
                        code="unknown_evidence",
                        claim_id=claim.id,
                        message=f"引用了不存在的证据：{', '.join(sorted(missing))}",
                    )
                )
            if self.require_fact_ledger:
                missing_facts = set(claim.fact_ids) - set(facts_by_id)
                if not claim.fact_ids:
                    issues.append(
                        VerificationIssue(
                            code="claim_without_facts",
                            claim_id=claim.id,
                            message="候选结论必须引用至少一条已核验事实。",
                        )
                    )
                if missing_facts:
                    issues.append(
                        VerificationIssue(
                            code="unknown_fact",
                            claim_id=claim.id,
                            message=f"引用了不存在的事实：{', '.join(sorted(missing_facts))}",
                        )
                    )
                if claim.kind == "fact" and claim.fact_ids and not missing_facts:
                    if len(claim.fact_ids) != 1:
                        issues.append(
                            VerificationIssue(
                                code="fact_claim_not_atomic",
                                claim_id=claim.id,
                                message="事实结论必须逐条引用一个原子事实。",
                            )
                        )
                    else:
                        fact = facts_by_id[claim.fact_ids[0]]
                        if claim.text != fact.text:
                            issues.append(
                                VerificationIssue(
                                    code="fact_ledger_mismatch",
                                    claim_id=claim.id,
                                    message="事实文本与事实账本不一致，禁止改写后发布。",
                                )
                            )
                        if not set(fact.evidence_ids).issubset(claim.evidence_ids):
                            issues.append(
                                VerificationIssue(
                                    code="fact_evidence_mismatch",
                                    claim_id=claim.id,
                                    message="事实结论没有完整继承账本中的证据引用。",
                                )
                            )
            if claim.kind in {"inference", "opinion"} and not claim.falsifier:
                issues.append(
                    VerificationIssue(
                        code="missing_falsifier",
                        claim_id=claim.id,
                        message="推论与观点必须说明反向验证条件。",
                    )
                )
            claim_has_issue = any(item.claim_id == claim.id for item in issues)
            if (
                self.require_entailment
                and claim.kind in {"inference", "opinion"}
                and not claim_has_issue
            ):
                if self.entailment_gate is None:
                    issues.append(
                        VerificationIssue(
                            code="entailment_verifier_unavailable",
                            claim_id=claim.id,
                            message="独立蕴含复核器不可用，分析性结论按关闭原则不发布。",
                        )
                    )
                    continue
                cited_evidence = [
                    evidence_by_id[item_id]
                    for item_id in claim.evidence_ids
                    if item_id in evidence_by_id
                ]
                cited_facts = [
                    facts_by_id[item_id] for item_id in claim.fact_ids if item_id in facts_by_id
                ]
                try:
                    verdict = self.entailment_gate.check(claim, cited_evidence, cited_facts)
                except Exception:
                    issues.append(
                        VerificationIssue(
                            code="entailment_verifier_unavailable",
                            claim_id=claim.id,
                            message="独立蕴含复核失败，分析性结论按关闭原则不发布。",
                        )
                    )
                    continue
                entailment_verdicts.append(verdict)
                if verdict.status != "entailed":
                    issues.append(
                        VerificationIssue(
                            code=f"entailment_{verdict.status}",
                            claim_id=claim.id,
                            message=f"独立复核未放行：{verdict.reason}",
                        )
                    )
        blocked_claim_ids = {item.claim_id for item in issues if item.claim_id is not None}
        has_run_level_issue = any(item.claim_id is None for item in issues)
        publishable_claim_ids = (
            []
            if has_run_level_issue
            else [claim.id for claim in claims if claim.id not in blocked_claim_ids]
        )
        return VerificationReport(
            passed=not issues,
            issues=issues,
            checked_claims=len(claims),
            publishable_claim_ids=publishable_claim_ids,
            entailment_verdicts=entailment_verdicts,
        )
