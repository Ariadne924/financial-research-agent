import unittest

from tools.model_reliability import ProbeOutcome, run_reliability_suite, summarize_outcomes


class _FakeRun:
    def __init__(self, *, status, stop_reason=None, model_calls=(), tool_results=()):
        self.status = status
        self.stop_reason = stop_reason
        self.model_calls = list(model_calls)
        self.tool_results = list(tool_results)
        self.events = []


class ModelReliabilityTests(unittest.TestCase):
    def test_summary_reports_success_latency_and_local_adapter_gate(self):
        report = summarize_outcomes(
            [
                ProbeOutcome(question="q1", status="completed", duration_ms=1000),
                ProbeOutcome(question="q2", status="completed", duration_ms=2000),
                ProbeOutcome(
                    question="q3",
                    status="degraded",
                    duration_ms=40000,
                    stop_reason="model_connection_error",
                ),
            ],
            success_threshold=0.98,
            p95_threshold_ms=30000,
        )

        self.assertAlmostEqual(report.success_rate, 2 / 3)
        self.assertEqual(report.p50_ms, 2000)
        self.assertEqual(report.p95_ms, 40000)
        self.assertTrue(report.recommend_local_adapter)
        self.assertIn("成功率", " ".join(report.reasons))
        self.assertIn("P95", " ".join(report.reasons))

    def test_suite_converts_runner_exceptions_to_failed_probe(self):
        def runner(question):
            if question == "bad":
                raise TimeoutError("provider timeout")
            return _FakeRun(status="completed")

        report = run_reliability_suite(["ok", "bad"], runner)

        self.assertEqual(report.total, 2)
        self.assertEqual(report.success_count, 1)
        self.assertEqual(report.outcomes[1].status, "failed")
        self.assertEqual(report.outcomes[1].error_type, "TimeoutError")

    def test_degraded_result_is_not_counted_as_model_success(self):
        report = run_reliability_suite(
            ["degraded"],
            lambda _question: _FakeRun(status="degraded", stop_reason="model_connection_error"),
        )

        self.assertEqual(report.success_rate, 0.0)
        self.assertEqual(report.failure_categories, {"model_connection_error": 1})


if __name__ == "__main__":
    unittest.main()
