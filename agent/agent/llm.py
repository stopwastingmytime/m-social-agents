"""Обёртка над DeepSeek Chat Completions API.

- Учитывает usage (prompt/completion/total) и пишет в журнал как result.
- Поддерживает tool_calls (function calling).
"""
from __future__ import annotations

import json
import os
import urllib.request
import urllib.error

from . import journal

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# накопленный расход по процессу (для README)
USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def _post(messages: list[dict], tools: list[dict] | None, task_id: int) -> dict:
    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0.1,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"DeepSeek HTTP {e.code}: {body[:500]}") from e

    usage = data.get("usage") or {}
    for k in USAGE:
        USAGE[k] += int(usage.get(k, 0))
    journal.write(
        task=str(task_id),
        actor="system",
        type="result",
        content=json.dumps({"llm_usage": usage, "model": MODEL}, ensure_ascii=False),
    )
    return data


def chat(messages: list[dict], tools: list[dict] | None, task_id: int) -> dict:
    """Вернуть choice.message (dict с content / tool_calls)."""
    data = _post(messages, tools, task_id)
    return data["choices"][0]["message"]
