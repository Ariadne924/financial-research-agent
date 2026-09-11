"""Strict structured model calls preserve the declared function contract."""

from __future__ import annotations

import json
import unittest
from unittest.mock import Mock, patch

from tools import llm_client


class StructuredLlmClientTests(unittest.TestCase):
    def test_chat_retries_transient_connection_failure(self) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
        with (
            patch.object(llm_client.settings, "DEEPSEEK_API_KEY", "test-key"),
            patch("tools.llm_client.time.sleep"),
            patch(
                "tools.llm_client.requests.post",
                side_effect=[ConnectionError("temporary outage"), response],
            ) as post,
        ):
            result = llm_client.chat(
                [{"role": "user", "content": "health check"}],
                timeout=3,
            )

        self.assertEqual(result, "OK")
        self.assertEqual(post.call_count, 2)

    def test_chat_does_not_retry_authentication_failure(self) -> None:
        response = Mock()
        response.status_code = 401
        response.text = "invalid key"
        with (
            patch.object(llm_client.settings, "DEEPSEEK_API_KEY", "test-key"),
            patch("tools.llm_client.time.sleep"),
            patch("tools.llm_client.requests.post", return_value=response) as post,
        ):
            with self.assertRaises(llm_client.LlmError) as raised:
                llm_client.chat(
                    [{"role": "user", "content": "health check"}],
                    timeout=3,
                )

        self.assertEqual(raised.exception.category, "authentication")
        self.assertFalse(raised.exception.retryable)
        self.assertEqual(post.call_count, 1)

    def test_call_specific_retry_budget_can_fail_fast(self) -> None:
        with (
            patch.object(llm_client.settings, "DEEPSEEK_API_KEY", "test-key"),
            patch.object(llm_client.settings, "LLM_MAX_RETRIES", 3),
            patch("tools.llm_client.time.sleep"),
            patch(
                "tools.llm_client.requests.post",
                side_effect=ConnectionError("connection interrupted"),
            ) as post,
        ):
            with self.assertRaises(llm_client.LlmError):
                llm_client.chat(
                    [{"role": "user", "content": "health check"}],
                    timeout=3,
                    max_retries=0,
                )

        self.assertEqual(post.call_count, 1)

    def test_repeated_outage_opens_circuit_and_skips_network_until_reset(self) -> None:
        llm_client.reset_model_gateway()
        try:
            with (
                patch.object(llm_client.settings, "DEEPSEEK_API_KEY", "test-key"),
                patch.object(llm_client.settings, "LLM_MAX_RETRIES", 0),
                patch.object(
                    llm_client.settings,
                    "LLM_CIRCUIT_FAILURE_THRESHOLD",
                    1,
                ),
                patch(
                    "tools.llm_client.requests.post",
                    side_effect=ConnectionError("provider offline"),
                ) as post,
            ):
                with self.assertRaises(llm_client.LlmError):
                    llm_client.chat([{"role": "user", "content": "first"}], timeout=1)
                with self.assertRaises(llm_client.LlmError) as raised:
                    llm_client.chat([{"role": "user", "content": "second"}], timeout=1)

            self.assertEqual(raised.exception.category, "circuit_open")
            self.assertEqual(post.call_count, 1)
            self.assertEqual(llm_client.model_gateway_status()["status"], "open")
        finally:
            llm_client.reset_model_gateway()

    def test_deepseek_structured_call_uses_strict_function_schema(self) -> None:
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "parse_research_question",
                                    "arguments": json.dumps(
                                        {"objective": "分析云南锗业财务表现"},
                                        ensure_ascii=False,
                                    ),
                                }
                            }
                        ]
                    }
                }
            ]
        }
        with (
            patch.object(llm_client.settings, "DEEPSEEK_API_KEY", "test-key"),
            patch("tools.llm_client.requests.post", return_value=response) as post,
        ):
            result = llm_client.chat_structured(
                system="extract",
                user="云南锗业财务如何",
                name="parse_research_question",
                schema={
                    "type": "object",
                    "properties": {"objective": {"type": "string"}},
                    "required": ["objective"],
                    "additionalProperties": False,
                },
            )

        payload = post.call_args.kwargs["json"]
        function = payload["tools"][0]["function"]
        self.assertEqual(payload["model"], llm_client.settings.MODEL_MAIN)
        self.assertTrue(function["strict"])
        self.assertEqual(function["parameters"]["additionalProperties"], False)
        self.assertEqual(result["objective"], "分析云南锗业财务表现")


if __name__ == "__main__":
    unittest.main()
