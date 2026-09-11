import unittest
from unittest.mock import patch

from agent.entailment import DeepSeekEntailmentGate, EntailmentVerdict
from agent.evidence_verifier import EvidenceVerifier
from agent.fact_ledger import FactRecord
from agent.schemas import Claim, Evidence


def _evidence() -> Evidence:
    return Evidence(
        id="E-1",
        source="annual-report.pdf",
        locator="p.10",
        excerpt="公司营业收入为 100 亿元。",
    )


def _fact() -> FactRecord:
    return FactRecord(
        fact_id="F-1",
        text="公司营业收入为 100 亿元。",
        evidence_ids=("E-1",),
        evidence_label="fact_source_reported",
    )


class FakeGate:
    def __init__(self, verdict="entailed", *, raises=False):
        self.verdict = verdict
        self.raises = raises
        self.calls = []

    def check(self, claim, evidence, facts):
        self.calls.append((claim, evidence, facts))
        if self.raises:
            raise TimeoutError("verifier timeout")
        return EntailmentVerdict(
            claim_id=claim.id,
            status=self.verdict,
            evidence_ids=claim.evidence_ids,
            reason="test verdict",
            verifier="fake-independent-verifier",
        )


class EntailmentGateTests(unittest.TestCase):
    def test_deepseek_gate_uses_verifier_role_and_full_cited_excerpt(self):
        claim = Claim(
            id="C-MODEL",
            text="收入增长可能改善经营杠杆。",
            kind="inference",
            evidence_ids=["E-1"],
            fact_ids=["F-1"],
            falsifier="费用率持续上升。",
        )
        with patch(
            "agent.entailment.llm_client.chat_json",
            return_value={"status": "entailed", "reason": "证据支持"},
        ) as model_call:
            gate = DeepSeekEntailmentGate(model="independent-model")
            verdict = gate.check(claim, [_evidence()], [_fact()])

        self.assertEqual(verdict.status, "entailed")
        self.assertEqual(model_call.call_args.kwargs["model"], "independent-model")
        self.assertIn("公司营业收入为 100 亿元。", model_call.call_args.args[1])
        self.assertEqual(gate.model_calls[0].stage, "entailment")
        self.assertIsNone(gate.model_calls[0].request_payload)

    def test_exact_ledger_fact_is_deterministically_publishable(self):
        gate = FakeGate("contradicted")
        report = EvidenceVerifier(
            require_fact_ledger=True,
            entailment_gate=gate,
            require_entailment=True,
        ).verify(
            [
                Claim(
                    id="C-1",
                    text="公司营业收入为 100 亿元。",
                    kind="fact",
                    evidence_ids=["E-1"],
                    fact_ids=["F-1"],
                )
            ],
            [_evidence()],
            [_fact()],
        )

        self.assertEqual(report.publishable_claim_ids, ["C-1"])
        self.assertEqual(gate.calls, [])

    def test_inference_is_released_only_when_independent_gate_entails_it(self):
        gate = FakeGate("entailed")
        claim = Claim(
            id="C-2",
            text="收入增长可能改善经营杠杆。",
            kind="inference",
            evidence_ids=["E-1"],
            fact_ids=["F-1"],
            falsifier="费用率持续上升。",
        )
        report = EvidenceVerifier(
            require_fact_ledger=True,
            entailment_gate=gate,
            require_entailment=True,
        ).verify([claim], [_evidence()], [_fact()])

        self.assertTrue(report.passed)
        self.assertEqual(report.publishable_claim_ids, ["C-2"])
        self.assertEqual(report.entailment_verdicts[0].status, "entailed")
        self.assertEqual(gate.calls[0][1][0].excerpt, "公司营业收入为 100 亿元。")

    def test_contradicted_or_insufficient_inference_is_blocked(self):
        for status in ("contradicted", "insufficient"):
            with self.subTest(status=status):
                claim = Claim(
                    id=f"C-{status}",
                    text="收入增长必然带来利润增长。",
                    kind="inference",
                    evidence_ids=["E-1"],
                    fact_ids=["F-1"],
                    falsifier="利润没有增长。",
                )
                report = EvidenceVerifier(
                    require_fact_ledger=True,
                    entailment_gate=FakeGate(status),
                    require_entailment=True,
                ).verify([claim], [_evidence()], [_fact()])

                self.assertFalse(report.passed)
                self.assertEqual(report.publishable_claim_ids, [])
                self.assertEqual(report.issues[-1].code, f"entailment_{status}")

    def test_verifier_failure_and_missing_verifier_fail_closed(self):
        claim = Claim(
            id="C-3",
            text="收入增长可能改善经营杠杆。",
            kind="inference",
            evidence_ids=["E-1"],
            fact_ids=["F-1"],
            falsifier="费用率持续上升。",
        )
        for gate in (None, FakeGate(raises=True)):
            with self.subTest(gate=type(gate).__name__):
                report = EvidenceVerifier(
                    require_fact_ledger=True,
                    entailment_gate=gate,
                    require_entailment=True,
                ).verify([claim], [_evidence()], [_fact()])

                self.assertEqual(report.publishable_claim_ids, [])
                self.assertEqual(report.issues[-1].code, "entailment_verifier_unavailable")


if __name__ == "__main__":
    unittest.main()
