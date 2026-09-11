"""DeepSeek LLM 客户端（OpenAI 兼容接口，requests 实现，零额外依赖）。

- 主引擎 MODEL_MAIN（deepseek-chat）
- 推理/长链任务 MODEL_REASON（deepseek-reasoner / R1）
- json_mode=True 返回 dict（结构化输出，用于字段抽取）
未配置 API key 时抛出 LlmError，调用方应优雅降级到规则逻辑。
"""

import json
import re
import threading
import time

import requests

from config import settings


class LlmError(Exception):
    """Stable model-gateway failure with retry and display semantics."""

    def __init__(
        self,
        message: str,
        *,
        category: str = "model_response",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.retryable = retryable


_RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
_CONNECTION_EXCEPTIONS = (
    ConnectionError,
    TimeoutError,
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,
)
_GATEWAY_LOCK = threading.Lock()
_GATEWAY_FAILURES = 0
_GATEWAY_OPENED_AT: float | None = None


def reset_model_gateway() -> None:
    """Close the process-local circuit, useful after network recovery."""
    global _GATEWAY_FAILURES, _GATEWAY_OPENED_AT
    with _GATEWAY_LOCK:
        _GATEWAY_FAILURES = 0
        _GATEWAY_OPENED_AT = None


def model_gateway_status() -> dict:
    """Return a secret-free health snapshot for UI and run diagnostics."""
    global _GATEWAY_FAILURES, _GATEWAY_OPENED_AT
    with _GATEWAY_LOCK:
        if _GATEWAY_OPENED_AT is None:
            return {"status": "closed", "consecutive_failures": _GATEWAY_FAILURES}
        elapsed = time.monotonic() - _GATEWAY_OPENED_AT
        remaining = max(0.0, settings.LLM_CIRCUIT_RESET_SECONDS - elapsed)
        if remaining <= 0:
            _GATEWAY_FAILURES = 0
            _GATEWAY_OPENED_AT = None
            return {"status": "closed", "consecutive_failures": 0}
        return {
            "status": "open",
            "consecutive_failures": _GATEWAY_FAILURES,
            "retry_after_seconds": round(remaining, 1),
        }


def _guard_circuit() -> None:
    health = model_gateway_status()
    if health["status"] == "open":
        raise LlmError(
            "模型网关暂时熔断，系统将使用确定性工具链；稍后自动恢复探测。",
            category="circuit_open",
            retryable=False,
        )


def _record_gateway_success() -> None:
    reset_model_gateway()


def _record_gateway_failure(error: LlmError) -> None:
    if error.category not in {
        "connection",
        "rate_limit",
        "provider_unavailable",
    }:
        return
    global _GATEWAY_FAILURES, _GATEWAY_OPENED_AT
    with _GATEWAY_LOCK:
        _GATEWAY_FAILURES += 1
        if _GATEWAY_FAILURES >= settings.LLM_CIRCUIT_FAILURE_THRESHOLD:
            _GATEWAY_OPENED_AT = time.monotonic()


def _http_error(response) -> LlmError:
    status = int(response.status_code)
    if status in {401, 403}:
        category = "authentication"
    elif status == 429:
        category = "rate_limit"
    elif status >= 500:
        category = "provider_unavailable"
    else:
        category = "request_rejected"
    return LlmError(
        f"HTTP {status}: {response.text[:300]}",
        category=category,
        retryable=status in _RETRYABLE_STATUS_CODES,
    )


def _post_json(payload: dict, *, timeout=None, max_retries=None):
    """POST once logically, hiding bounded retries behind the gateway seam."""
    _guard_circuit()
    url = settings.DEEPSEEK_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    retry_budget = settings.LLM_MAX_RETRIES if max_retries is None else max_retries
    attempts = retry_budget + 1
    for attempt in range(attempts):
        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=(
                    settings.LLM_CONNECT_TIMEOUT,
                    timeout or settings.LLM_TIMEOUT,
                ),
            )
            if response.status_code == 200:
                _record_gateway_success()
                return response
            error = _http_error(response)
        except _CONNECTION_EXCEPTIONS as exc:
            error = LlmError(
                f"{type(exc).__name__}: {exc}",
                category="connection",
                retryable=True,
            )
        if not error.retryable or attempt == attempts - 1:
            _record_gateway_failure(error)
            raise error
        time.sleep(settings.LLM_RETRY_BACKOFF * (2**attempt))
    raise AssertionError("unreachable")


def chat(
    messages,
    model=None,
    temperature=0.0,
    json_mode=False,
    max_tokens=None,
    timeout=None,
    max_retries=None,
) -> object:
    """调用 DeepSeek chat 接口。

    messages: [{"role": "system"|"user", "content": str}, ...]
    json_mode=True 时返回解析后的 dict/list；否则返回文本 str。
    """
    if not settings.has_llm():
        raise LlmError(
            "未配置 DEEPSEEK_API_KEY（请复制 config/.env.example 为 config/.env 并填入 key）",
            category="configuration",
        )
    model = model or settings.MODEL_MAIN
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if max_tokens:
        payload["max_tokens"] = max_tokens
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    resp = _post_json(payload, timeout=timeout, max_retries=max_retries)
    content = resp.json()["choices"][0]["message"]["content"]

    if not json_mode:
        return content

    # 剥离 markdown 围栏后解析 JSON
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
        raise LlmError(f"JSON 解析失败: {content[:300]}") from None


def chat_json(system: str, user: str, model=None, **kw) -> object:
    """便捷：system + user -> 结构化 JSON。"""
    return chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        model=model,
        json_mode=True,
        **kw,
    )


def chat_structured(
    system: str,
    user: str,
    name: str,
    schema: dict,
    model=None,
    timeout=None,
) -> dict:
    """Call DeepSeek through one strict function schema and return arguments.

    The model may only propose structured arguments.  Callers remain
    responsible for Pydantic validation and for executing any requested work.
    """
    if not settings.has_llm():
        raise LlmError(
            "未配置 DEEPSEEK_API_KEY（请复制 config/.env.example 为 config/.env 并填入 key）",
            category="configuration",
        )
    payload = {
        # DeepSeek's thinking/reasoner mode currently rejects forced
        # tool_choice, so strict schema extraction must use deepseek-chat.
        "model": model or settings.MODEL_MAIN,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.0,
        "stream": False,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": "返回经过约束的结构化研究任务字段。",
                    "strict": True,
                    "parameters": schema,
                },
            }
        ],
        "tool_choice": {"type": "function", "function": {"name": name}},
    }
    response = _post_json(payload, timeout=timeout)
    message = response.json()["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if not calls:
        raise LlmError("strict function call 未返回 tool_calls")
    function = calls[0].get("function", {})
    if function.get("name") != name:
        raise LlmError(f"strict function 名称不匹配: {function.get('name')}")
    try:
        arguments = json.loads(function.get("arguments", ""))
    except json.JSONDecodeError as exc:
        raise LlmError("strict function arguments 不是合法 JSON") from exc
    if not isinstance(arguments, dict):
        raise LlmError("strict function arguments 必须是 JSON object")
    return arguments


def chat_text(system: str, user: str, model=None, **kw) -> str:
    """便捷：system + user -> 文本。"""
    return chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        model=model,
        json_mode=False,
        **kw,
    )
