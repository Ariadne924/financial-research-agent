"""Single local-development entry point for checks, tests and the web app."""

import argparse
import importlib.util
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUPPORTED_MIN = (3, 11)
SUPPORTED_MAX = (3, 13)
REQUIRED_FILES = ("pyproject.toml", "requirements.lock", "config/.env.example")
RUNTIME_IMPORTS = (
    "dotenv",
    "fitz",
    "numpy",
    "openpyxl",
    "pandas",
    "pdfplumber",
    "plotly",
    "requests",
    "streamlit",
)
SECRET_PATTERN = re.compile(
    r"(?i)(?:api[_-]?key|token|secret)\s*[:=]\s*[\"']([A-Za-z0-9_\-]{24,})[\"']"
)


@dataclass(frozen=True)
class CheckReport:
    errors: tuple[str, ...]
    warnings: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.errors


def check_project(root: Path, python_version: tuple[int, int]) -> CheckReport:
    errors = []
    if not (SUPPORTED_MIN <= python_version < SUPPORTED_MAX):
        errors.append(
            f"当前 Python {python_version[0]}.{python_version[1]} 不受支持；"
            "请安装 Python 3.11 或 3.12 后运行 .\\scripts\\setup.ps1。"
        )
    for relative in REQUIRED_FILES:
        if not (root / relative).is_file():
            errors.append(f"缺少 {relative}；请从完整项目副本恢复该文件。")
    return CheckReport(tuple(errors))


def find_exposed_secrets(root: Path) -> tuple[str, ...]:
    findings = []
    ignored_parts = {".venv", ".git", "__pycache__", "logs"}
    allowed_suffixes = {".py", ".json", ".toml", ".yaml", ".yml", ".ps1", ".bat"}
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in allowed_suffixes:
            continue
        if ignored_parts.intersection(path.parts) or path.name.endswith(".example"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            if SECRET_PATTERN.search(line):
                findings.append(f"{path.relative_to(root)}:{line_number}")
    return tuple(findings)


def find_format_violations(root: Path) -> tuple[str, ...]:
    findings = []
    ignored_parts = {".venv", ".git", "__pycache__", "logs", "data"}
    for path in root.rglob("*.py"):
        if ignored_parts.intersection(path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            if line.rstrip() != line:
                findings.append(f"{path.relative_to(root)}:{line_number}: 行尾空格")
            if "\t" in line:
                findings.append(f"{path.relative_to(root)}:{line_number}: Tab 缩进")
        if text and not text.endswith("\n"):
            findings.append(f"{path.relative_to(root)}: 文件末尾缺少换行")
    return tuple(findings)


def _run(args: Sequence[str]) -> int:
    print("+", " ".join(args))
    try:
        # Every command comes from the closed argparse choices below; user text is never executed.
        return subprocess.run(args, cwd=ROOT, check=False).returncode  # noqa: S603
    except OSError as exc:
        print(f"[错误] 无法启动质量工具 {args[2] if len(args) > 2 else args[0]}：{exc}")
        print("        请确认依赖来自 requirements-dev.lock，或在 CI 中重试。")
        return 1


def _run_many(commands: Iterable[Sequence[str]]) -> int:
    for command in commands:
        code = _run(command)
        if code:
            return code
    return 0


def _installed_dependency_errors() -> list[str]:
    return [name for name in RUNTIME_IMPORTS if importlib.util.find_spec(name) is None]


def command_check() -> int:
    report = check_project(ROOT, sys.version_info[:2])
    for error in report.errors:
        print(f"[错误] {error}")
    if report.ok:
        missing = _installed_dependency_errors()
        if missing:
            print("[错误] 缺少运行依赖：" + ", ".join(missing))
            print("        请运行 .\\scripts\\setup.ps1 安装锁定依赖。")
            return 1
        print(
            f"[通过] Python {sys.version_info.major}.{sys.version_info.minor} 与项目文件预检通过。"
        )
    return 0 if report.ok else 1


def command_test() -> int:
    return _run_many(
        [
            [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test*.py", "-v"],
            [sys.executable, "web/test_app.py"],
        ]
    )


def command_quality() -> int:
    if command_check():
        return 1
    findings = find_exposed_secrets(ROOT)
    if findings:
        print("[错误] 源码中疑似存在明文凭据：" + ", ".join(findings))
        return 1
    formatting = find_format_violations(ROOT)
    if formatting:
        print("[错误] 源码格式不合格：" + ", ".join(formatting))
        return 1
    return _run_many(
        [
            [sys.executable, "-m", "pip", "check"],
            [
                sys.executable,
                "-m",
                "ruff",
                "check",
                "agent",
                "computation",
                "config",
                "financial_core",
                "tools",
                "web",
            ],
            [
                sys.executable,
                "-m",
                "ruff",
                "format",
                "--check",
                "agent",
                "computation",
                "config",
                "financial_core",
                "tools",
                "web",
            ],
            [
                sys.executable,
                "-m",
                "compileall",
                "-q",
                "agent",
                "computation",
                "config",
                "financial_core",
                "tools",
                "web",
            ],
            [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test*.py", "-v"],
            [sys.executable, "web/test_app.py"],
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="金融投研智能体开发入口")
    parser.add_argument(
        "command",
        choices=(
            "check",
            "test",
            "quality",
            "web",
            "pipeline",
            "benchmark",
            "pe-history",
            "model-reliability",
            "corpus-index",
            "period-financials",
            "rag-eval",
            "rating-index",
            "rating-eval",
        ),
    )
    args = parser.parse_args(argv)
    if args.command == "check":
        return command_check()
    if args.command == "test":
        return command_test()
    if args.command == "quality":
        return command_quality()
    if args.command == "web":
        return _run([sys.executable, "-m", "streamlit", "run", "web/app.py"])
    if args.command == "benchmark":
        return _run([sys.executable, "-m", "computation.ml_benchmark"])
    if args.command == "pe-history":
        return _run([sys.executable, "-m", "tools.pe_history_fetcher"])
    if args.command == "model-reliability":
        return _run([sys.executable, "-m", "tools.model_reliability"])
    if args.command == "corpus-index":
        return _run([sys.executable, "-m", "tools.corpus_retrieval"])
    if args.command == "period-financials":
        return _run([sys.executable, "-m", "tools.period_financials"])
    if args.command == "rag-eval":
        return _run([sys.executable, "-m", "tests.golden_set.evaluate_rag"])
    if args.command == "rating-index":
        return _run([sys.executable, "-m", "tools.rating_fact_store"])
    if args.command == "rating-eval":
        return _run([sys.executable, "-m", "tests.golden_set.evaluate_rating_credibility"])
    return _run([sys.executable, "-m", "agent.pipeline"])


if __name__ == "__main__":
    raise SystemExit(main())
