# -*- coding: utf-8 -*-
"""DeepSeek LLM 客户端（OpenAI 兼容接口，requests 实现，零额外依赖）。

- 主引擎 MODEL_MAIN（deepseek-chat）
- 推理/长链任务 MODEL_REASON（deepseek-reasoner / R1）
- json_mode=True 返回 dict（结构化输出，用于字段抽取）
未配置 API key 时抛出 LlmError，调用方应优雅降级到规则逻辑。
"""

import json
import re
import requests

from config import settings


class LlmError(Exception):
    """LLM 调用失败（未配置 key / 网络 / JSON 解析）。"""


def chat(
    messages, model=None, temperature=0.0, json_mode=False, max_tokens=None, timeout=None
) -> object:
    """调用 DeepSeek chat 接口。

    messages: [{"role": "system"|"user", "content": str}, ...]
    json_mode=True 时返回解析后的 dict/list；否则返回文本 str。
    """
    if not settings.has_llm():
        raise LlmError(
            "未配置 DEEPSEEK_API_KEY（请复制 config/.env.example 为 config/.env 并填入 key）"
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

    url = settings.DEEPSEEK_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    resp = requests.post(
        url, json=payload, headers=headers, timeout=timeout or settings.LLM_TIMEOUT
    )
    if resp.status_code != 200:
        raise LlmError(f"HTTP {resp.status_code}: {resp.text[:300]}")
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
        raise LlmError(f"JSON 解析失败: {content[:300]}")


def chat_json(system: str, user: str, model=None, **kw) -> object:
    """便捷：system + user -> 结构化 JSON。"""
    return chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        model=model,
        json_mode=True,
        **kw,
    )


def chat_text(system: str, user: str, model=None, **kw) -> str:
    """便捷：system + user -> 文本。"""
    return chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        model=model,
        json_mode=False,
        **kw,
    )
