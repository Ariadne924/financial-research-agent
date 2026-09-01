# -*- coding: utf-8 -*-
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

    def test_environment_can_override_runtime_parameters(self):
        settings = load_settings(
            environ={
                "LLM_TIMEOUT": "45",
                "RESEARCH_REPORT_YEARS": "2023,2025",
                "DEEPSEEK_API_KEY": "secret-value",
            }
        )

        self.assertEqual(settings.llm_timeout_seconds, 45)
        self.assertEqual(settings.report_years, (2023, 2025))
        self.assertTrue(settings.has_llm)
        self.assertNotIn("secret-value", repr(settings))

    def test_invalid_timeout_has_actionable_error(self):
        with self.assertRaisesRegex(ConfigurationError, "LLM_TIMEOUT.*正整数"):
            load_settings(environ={"LLM_TIMEOUT": "soon"})

    def test_invalid_year_list_has_actionable_error(self):
        with self.assertRaisesRegex(ConfigurationError, "RESEARCH_REPORT_YEARS"):
            load_settings(environ={"RESEARCH_REPORT_YEARS": "2025,next"})


if __name__ == "__main__":
    unittest.main()
