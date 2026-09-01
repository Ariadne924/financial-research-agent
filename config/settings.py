# -*- coding: utf-8 -*-
"""Validated runtime configuration with backward-compatible aliases."""

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Mapping, Optional, Tuple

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
    llm_timeout_seconds: int = 120
    report_years: Tuple[int, ...] = ()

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


def _years(raw: str) -> Tuple[int, ...]:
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
    environ: Optional[Mapping[str, str]] = None,
    root: Optional[Path] = None,
) -> Settings:
    values = os.environ if environ is None else environ
    workspace = Path(root or DEFAULT_ROOT).resolve()
    return Settings(
        root_dir=workspace,
        data_dir=workspace / "data",
        logs_dir=workspace / "logs",
        output_dir=workspace / "logs" / "output",
        deepseek_api_key=values.get("DEEPSEEK_API_KEY", "").strip(),
        deepseek_base_url=values.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
        model_main=values.get("MODEL_MAIN", "deepseek-chat").strip(),
        model_reason=values.get("MODEL_REASON", "deepseek-reasoner").strip(),
        llm_timeout_seconds=_positive_int(values.get("LLM_TIMEOUT", "120"), "LLM_TIMEOUT"),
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
LLM_TIMEOUT = SETTINGS.llm_timeout_seconds
REPORT_YEARS = SETTINGS.report_years


def has_llm() -> bool:
    return SETTINGS.has_llm
