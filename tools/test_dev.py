import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.dev import check_project, find_exposed_secrets, find_format_violations, main


class ProjectCheckTests(unittest.TestCase):
    def test_supported_workspace_passes_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("pyproject.toml", "requirements.lock", "config/.env.example"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()

            report = check_project(root, python_version=(3, 12))

        self.assertTrue(report.ok)
        self.assertEqual(report.errors, ())

    def test_unsupported_python_has_actionable_error(self):
        report = check_project(Path.cwd(), python_version=(3, 10))

        self.assertFalse(report.ok)
        self.assertIn("Python 3.11 或 3.12", " ".join(report.errors))

    def test_missing_lock_file_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pyproject.toml").touch()
            (root / "config").mkdir()
            (root / "config" / ".env.example").touch()

            report = check_project(root, python_version=(3, 12))

        self.assertFalse(report.ok)
        self.assertIn("requirements.lock", " ".join(report.errors))

    def test_secret_scan_finds_source_credentials_but_ignores_examples(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exposed = 'TOKEN = "' + ("a" * 32) + '"'
            (root / "unsafe.py").write_text(exposed, encoding="utf-8")
            (root / ".env.example").write_text("TOKEN=replace-me", encoding="utf-8")

            findings = find_exposed_secrets(root)

        self.assertEqual(len(findings), 1)
        self.assertIn("unsafe.py", findings[0])

    def test_format_scan_reports_whitespace_and_missing_final_newline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bad.py").write_text("value = 1 \n\tvalue = 2", encoding="utf-8")

            findings = find_format_violations(root)

        self.assertEqual(len(findings), 3)

    @patch("tools.dev._run", return_value=0)
    def test_model_reliability_command_uses_versioned_module(self, run):
        self.assertEqual(main(["model-reliability"]), 0)
        self.assertIn("tools.model_reliability", run.call_args.args[0])

    @patch("tools.dev._run", return_value=0)
    def test_corpus_index_command_uses_versioned_retrieval_module(self, run):
        self.assertEqual(main(["corpus-index"]), 0)
        self.assertIn("tools.corpus_retrieval", run.call_args.args[0])

    @patch("tools.dev._run", return_value=0)
    def test_period_financials_command_uses_period_dataset_builder(self, run):
        self.assertEqual(main(["period-financials"]), 0)
        self.assertIn("tools.period_financials", run.call_args.args[0])

    @patch("tools.dev._run", return_value=0)
    def test_rag_eval_command_uses_golden_set_module(self, run):
        self.assertEqual(main(["rag-eval"]), 0)
        self.assertIn("tests.golden_set.evaluate_rag", run.call_args.args[0])

    @patch("tools.dev._run", return_value=0)
    def test_rating_index_command_uses_versioned_fact_store(self, run):
        self.assertEqual(main(["rating-index"]), 0)
        self.assertIn("tools.rating_fact_store", run.call_args.args[0])

    @patch("tools.dev._run", return_value=0)
    def test_rating_eval_command_uses_golden_set_module(self, run):
        self.assertEqual(main(["rating-eval"]), 0)
        self.assertIn("tests.golden_set.evaluate_rating_credibility", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
