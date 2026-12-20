"""Журнал событий в /var/log/agent/journal.jsonl.

Формат соответствует контракту:
{"ts": "...", "task": "7", "actor": "ops", "type": "command", "content": "...", "exit_code": 3}
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

JOURNAL_PATH = Path(os.environ.get("JOURNAL_PATH", "/var/log/agent/journal.jsonl"))
_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(
    *,
    task: str,
    actor: str,
    type: str,
    content: str,
    exit_code: int | None = None,
    extra: dict | None = None,
) -> None:
    event = {
        "ts": _now(),
        "task": str(task),
        "actor": actor,
        "type": type,
        "content": content,
    }
    if exit_code is not None:
        event["exit_code"] = int(exit_code)
    if extra:
        event.update(extra)

    JOURNAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, ensure_ascii=False)
    with _lock:
        with JOURNAL_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
