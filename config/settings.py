"""Validated runtime configuration with backward-compatible aliases."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:

    def load_dotenv(*_args, **_kwargs):
        return False


SUPPORTED_PYTHON = ">=3.11,<3.13"
DEFAULT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = DEFAULT_ROOT / "config" / ".env"
load_dotenv(ENV_FILE)


class ConfigurationError(ValueError):
    """A runtime setting is invalid and the process should not start."""


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    data_dir: Path
    logs_dir: Path
    output_dir: Path
    deepseek_api_key: str = field(default="", repr=False)
    deepseek_base_url: str = "https://api.deepseek.com"
    model_main: str = "deepseek-chat"
    model_reason: str = "deepseek-reasoner"
    model_decision: str = "deepseek-chat"
    model_analysis: str = "deepseek-reasoner"
    model_verifier: str = "deepseek-chat"
    llm_timeout_seconds: int = 120
    llm_connect_timeout_seconds: int = 5
    llm_max_retries: int = 2
    llm_decision_timeout_seconds: int = 30
    llm_decision_max_retries: int = 0
    llm_retry_backoff_seconds: float = 0.5
    llm_circuit_failure_threshold: int = 3
    llm_circuit_reset_seconds: int = 30
    report_years: tuple[int, ...] = ()

    @property
    def has_llm(self) -> bool:
        return bool(self.deepseek_api_key)


def _positive_int(raw: str, name: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} 必须是正整数，当前值为 {raw!r}。") from exc
    if value <= 0:
        raise ConfigurationError(f"{name} 必须是正整数，当前值为 {raw!r}。")
    return value


def _non_negative_int(raw: str, name: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} 必须是非负整数，当前值为 {raw!r}。") from exc
    if value < 0:
        raise ConfigurationError(f"{name} 必须是非负整数，当前值为 {raw!r}。")
    return value


def _non_negative_float(raw: str, name: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} 必须是非负数，当前值为 {raw!r}。") from exc
    if value < 0:
        raise ConfigurationError(f"{name} 必须是非负数，当前值为 {raw!r}。")
    return value


def _years(raw: str) -> tuple[int, ...]:
    if not raw.strip():
        return ()
    try:
        years = tuple(sorted({int(item.strip()) for item in raw.split(",") if item.strip()}))
    except ValueError as exc:
        raise ConfigurationError(
            "RESEARCH_REPORT_YEARS 必须是逗号分隔的四位年份，例如 2021,2025。"
        ) from exc
    if any(year < 2000 or year > 2100 for year in years):
        raise ConfigurationError("RESEARCH_REPORT_YEARS 仅支持 2000–2100 年。")
    return years


def load_settings(
    environ: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> Settings:
    values = os.environ if environ is None else environ
    workspace = Path(root or DEFAULT_ROOT).resolve()
    model_main = values.get("MODEL_MAIN", "deepseek-chat").strip()
    model_reason = values.get("MODEL_REASON", "deepseek-reasoner").strip()
    return Settings(
        root_dir=workspace,
        data_dir=workspace / "data",
        logs_dir=workspace / "logs",
        output_dir=workspace / "logs" / "output",
        deepseek_api_key=values.get("DEEPSEEK_API_KEY", "").strip(),
        deepseek_base_url=values.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
        model_main=model_main,
        model_reason=model_reason,
        model_decision=values.get("MODEL_DECISION", model_main).strip(),
        model_analysis=values.get("MODEL_ANALYSIS", model_reason).strip(),
        model_verifier=values.get("MODEL_VERIFIER", model_main).strip(),
        llm_timeout_seconds=_positive_int(values.get("LLM_TIMEOUT", "120"), "LLM_TIMEOUT"),
        llm_connect_timeout_seconds=_positive_int(
            values.get("LLM_CONNECT_TIMEOUT", "5"), "LLM_CONNECT_TIMEOUT"
        ),
        llm_max_retries=_non_negative_int(values.get("LLM_MAX_RETRIES", "2"), "LLM_MAX_RETRIES"),
        llm_decision_timeout_seconds=_positive_int(
            values.get("LLM_DECISION_TIMEOUT", "30"),
            "LLM_DECISION_TIMEOUT",
        ),
        llm_decision_max_retries=_non_negative_int(
            values.get("LLM_DECISION_MAX_RETRIES", "0"),
            "LLM_DECISION_MAX_RETRIES",
        ),
        llm_retry_backoff_seconds=_non_negative_float(
            values.get("LLM_RETRY_BACKOFF", "0.5"), "LLM_RETRY_BACKOFF"
        ),
        llm_circuit_failure_threshold=_positive_int(
            values.get("LLM_CIRCUIT_FAILURE_THRESHOLD", "3"),
            "LLM_CIRCUIT_FAILURE_THRESHOLD",
        ),
        llm_circuit_reset_seconds=_positive_int(
            values.get("LLM_CIRCUIT_RESET_SECONDS", "30"),
            "LLM_CIRCUIT_RESET_SECONDS",
        ),
        report_years=_years(values.get("RESEARCH_REPORT_YEARS", "")),
    )


SETTINGS = load_settings()
BASE_DIR = SETTINGS.root_dir
DATA_DIR = SETTINGS.data_dir
LOGS_DIR = SETTINGS.logs_dir
OUTPUT_DIR = SETTINGS.output_dir
DEEPSEEK_API_KEY = SETTINGS.deepseek_api_key
DEEPSEEK_BASE_URL = SETTINGS.deepseek_base_url
MODEL_MAIN = SETTINGS.model_main
MODEL_REASON = SETTINGS.model_reason
MODEL_DECISION = SETTINGS.model_decision
MODEL_ANALYSIS = SETTINGS.model_analysis
MODEL_VERIFIER = SETTINGS.model_verifier
LLM_TIMEOUT = SETTINGS.llm_timeout_seconds
LLM_CONNECT_TIMEOUT = SETTINGS.llm_connect_timeout_seconds
LLM_MAX_RETRIES = SETTINGS.llm_max_retries
LLM_DECISION_TIMEOUT = SETTINGS.llm_decision_timeout_seconds
LLM_DECISION_MAX_RETRIES = SETTINGS.llm_decision_max_retries
LLM_RETRY_BACKOFF = SETTINGS.llm_retry_backoff_seconds
LLM_CIRCUIT_FAILURE_THRESHOLD = SETTINGS.llm_circuit_failure_threshold
LLM_CIRCUIT_RESET_SECONDS = SETTINGS.llm_circuit_reset_seconds
REPORT_YEARS = SETTINGS.report_years


def has_llm() -> bool:
    return SETTINGS.has_llm
