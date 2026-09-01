"""Deterministic claim/evidence gates; LLM prose cannot bypass these checks."""

from agent.schemas import Claim, Evidence, VerificationIssue, VerificationReport


class EvidenceVerifier:
    def verify(self, claims: list[Claim], evidence: list[Evidence]) -> VerificationReport:
        evidence_ids = {item.id for item in evidence}
        issues: list[VerificationIssue] = []
        if not claims:
            issues.append(
                VerificationIssue(
                    code="no_claims",
                    message="未形成可核验结论，不能标记为完成。",
                )
            )
        for claim in claims:
            missing = set(claim.evidence_ids) - evidence_ids
            if claim.kind == "fact" and not claim.evidence_ids:
                issues.append(
                    VerificationIssue(
                        code="fact_without_evidence",
                        claim_id=claim.id,
                        message="事实结论必须绑定至少一条证据。",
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
            if claim.kind in {"inference", "opinion"} and not claim.falsifier:
                issues.append(
                    VerificationIssue(
                        code="missing_falsifier",
                        claim_id=claim.id,
                        message="推论与观点必须说明反向验证条件。",
                    )
                )
        return VerificationReport(
            passed=not issues,
            issues=issues,
            checked_claims=len(claims),
        )
