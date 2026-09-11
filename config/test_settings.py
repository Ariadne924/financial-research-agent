import tempfile
import unittest
from pathlib import Path

from config.settings import ConfigurationError, load_settings


class SettingsTests(unittest.TestCase):
    def test_defaults_are_rooted_in_the_selected_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = load_settings(environ={}, root=root)

        resolved_root = root.resolve()
        self.assertEqual(settings.data_dir, resolved_root / "data")
        self.assertEqual(settings.output_dir, resolved_root / "logs" / "output")
        self.assertEqual(settings.model_main, "deepseek-chat")
        self.assertEqual(settings.model_decision, "deepseek-chat")
        self.assertEqual(settings.model_analysis, "deepseek-reasoner")
        self.assertEqual(settings.model_verifier, "deepseek-chat")

    def test_environment_can_override_runtime_parameters(self):
        settings = load_settings(
            environ={
                "LLM_TIMEOUT": "45",
                "LLM_CONNECT_TIMEOUT": "4",
                "LLM_MAX_RETRIES": "1",
                "LLM_DECISION_TIMEOUT": "20",
                "LLM_DECISION_MAX_RETRIES": "0",
                "LLM_RETRY_BACKOFF": "0.25",
                "RESEARCH_REPORT_YEARS": "2023,2025",
                "DEEPSEEK_API_KEY": "secret-value",
                "MODEL_DECISION": "decision-model",
                "MODEL_ANALYSIS": "analysis-model",
                "MODEL_VERIFIER": "verifier-model",
            }
        )

        self.assertEqual(settings.llm_timeout_seconds, 45)
        self.assertEqual(settings.llm_connect_timeout_seconds, 4)
        self.assertEqual(settings.llm_max_retries, 1)
        self.assertEqual(settings.llm_decision_timeout_seconds, 20)
        self.assertEqual(settings.llm_decision_max_retries, 0)
        self.assertEqual(settings.llm_retry_backoff_seconds, 0.25)
        self.assertEqual(settings.report_years, (2023, 2025))
        self.assertEqual(settings.model_decision, "decision-model")
        self.assertEqual(settings.model_analysis, "analysis-model")
        self.assertEqual(settings.model_verifier, "verifier-model")
        self.assertTrue(settings.has_llm)
        self.assertNotIn("secret-value", repr(settings))

    def test_legacy_model_names_remain_role_defaults(self):
        settings = load_settings(
            environ={
                "MODEL_MAIN": "legacy-main",
                "MODEL_REASON": "legacy-reason",
            }
        )

        self.assertEqual(settings.model_decision, "legacy-main")
        self.assertEqual(settings.model_analysis, "legacy-reason")
        self.assertEqual(settings.model_verifier, "legacy-main")

    def test_invalid_timeout_has_actionable_error(self):
        with self.assertRaisesRegex(ConfigurationError, "LLM_TIMEOUT.*正整数"):
            load_settings(environ={"LLM_TIMEOUT": "soon"})

    def test_invalid_year_list_has_actionable_error(self):
        with self.assertRaisesRegex(ConfigurationError, "RESEARCH_REPORT_YEARS"):
            load_settings(environ={"RESEARCH_REPORT_YEARS": "2025,next"})


if __name__ == "__main__":
    unittest.main()
