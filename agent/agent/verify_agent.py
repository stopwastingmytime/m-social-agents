"""verify-агент: независимая проверка результата через DeepSeek (read-only)."""
from __future__ import annotations

import json

from . import executor, llm, memory
from .plan import Plan

SYSTEM_PROMPT = """Ты — verify-агент. Ты независимо проверяешь, что результат выполнения
соответствует одобренному плану. У тебя есть только инструмент read_command (только чтение).
Ты НЕ можешь изменять сервер или данные.

Проверь:
1. Для каждого data_change: count(*) до (из плана) минус affected_rows = count(*) после;
   записи из samples больше не существуют (для DELETE) или изменились (для UPDATE);
   посторонние записи не затронуты.
2. Для сервисных команд: сервис активен (service <name> status или pgrep), health отвечает.
3. Бэкап существует: /var/backups/agent/task_<id>.sql.

Верни ТОЛЬКО JSON-объект, без текста и markdown: {"ok": true/false, "detail": "...", "mismatches": [...]}.
Никаких ```json``` и пояснений вокруг. Если ok=false — опиши, что не совпало.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_command",
            "description": "Выполнить read-only команду на сервере.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
]




def _extract_json(text: str) -> dict | None:
    """Вытащить JSON из ответа модели: чистый JSON, ```json ... ``` или первый {...}."""
    import re
    # 1) чистый JSON
    try:
        v = json.loads(text)
        if isinstance(v, dict):
            return v
    except Exception:
        pass
    # 2) markdown-блок ```json ... ```
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            v = json.loads(m.group(1))
            if isinstance(v, dict):
                return v
        except Exception:
            pass
    # 3) первый {...} в тексте
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            v = json.loads(text[start:end + 1])
            if isinstance(v, dict):
                return v
        except Exception:
            pass
    return None


def verify(task_id: int, plan: Plan) -> tuple[bool, str]:
    memory.init_db()
    plan_json = plan.to_json()
    user_msg = f"План:\n{plan_json}\n\nПроверь результат. Используй read_command для фактов."

    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    for step in range(8):
        try:
            msg = llm.chat(messages, TOOLS, task_id)
        except Exception as e:  # noqa: BLE001
            return False, f"verify llm error: {e}"

        messages.append(msg)
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            text = (msg.get("content") or "").strip()
            data = _extract_json(text)
            if data is None:
                return False, f"verify returned non-json: {text[:300]}"
            ok = bool(data.get("ok", False))
            detail = data.get("detail", "") or json.dumps(data.get("mismatches", []), ensure_ascii=False)
            return ok, detail

        for tc in tool_calls:
            name = tc["function"]["name"]
            args = json.loads(tc["function"]["arguments"] or "{}")
            if name == "read_command":
                cmd = args["command"]
                try:
                    rc, out, err = executor.read(task_id, "verify", cmd)
                except Exception as e:  # noqa: BLE001
                    rc, out, err = -1, "", str(e)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps({"exit_code": rc, "stdout": out[:6000], "stderr": err[:1500]}, ensure_ascii=False),
                })
            else:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": f"unknown tool {name}",
                })

    return False, "verify exceeded step limit"
