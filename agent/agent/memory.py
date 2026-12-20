"""Память агента: факты о сервере и ошибки. SQLite в volume agent_memory."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

MEMORY_PATH = Path(os.environ.get("MEMORY_PATH", "/var/lib/agent/memory.db"))
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mistakes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    command TEXT,
    error TEXT,
    lesson TEXT,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect() -> sqlite3.Connection:
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(MEMORY_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(SCHEMA)


def set_fact(key: str, value: str) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO facts (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, _now()),
        )


def get_fact(key: str) -> str | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT value FROM facts WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None


def all_facts(limit: int = 50) -> list[dict]:
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT key, value, updated_at FROM facts ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def add_mistake(task_id: int, command: str, error: str, lesson: str) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO mistakes (task_id, command, error, lesson, created_at) VALUES (?, ?, ?, ?, ?)",
            (task_id, command, error[:500], lesson[:500], _now()),
        )


def recent_mistakes(limit: int = 10) -> list[dict]:
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT task_id, command, error, lesson, created_at FROM mistakes ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def facts_for_prompt(limit: int = 20) -> str:
    facts = all_facts(limit)
    mistakes = recent_mistakes(5)
    lines = []
    if facts:
        lines.append("Что я уже знаю о сервере (из прошлых задач):")
        for f in facts:
            lines.append(f"- {f['key']} = {f['value']}")
    if mistakes:
        lines.append("Прошлые ошибки, которых стоит избегать:")
        for m in mistakes:
            lines.append(f"- команда `{m['command']}` → {m['error']} (урок: {m['lesson']})")
    return "\n".join(lines) if lines else ""
