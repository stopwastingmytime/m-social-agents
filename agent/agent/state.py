"""Состояние задач и approval-токенов в SQLite (volume agent_state)."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

STATE_PATH = Path(os.environ.get("STATE_PATH", "/var/lib/agent-state/state.db"))
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    state TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    request TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0,
    approval_token TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
    token TEXT PRIMARY KEY,
    task_id INTEGER NOT NULL,
    plan_id INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS token_steps (
    token TEXT NOT NULL,
    step_index INTEGER NOT NULL,
    command TEXT NOT NULL,
    executed_at TEXT NOT NULL,
    PRIMARY KEY (token, step_index)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect() -> sqlite3.Connection:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(STATE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(SCHEMA)


def create_task(request: str, state: str = "investigating") -> int:
    with _lock, _connect() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (state, message, request, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (state, "Задача принята, идёт исследование", request, _now(), _now()),
        )
        return int(cur.lastrowid)


def update_task(task_id: int, *, state: str | None = None, message: str | None = None) -> None:
    fields, values = [], []
    if state is not None:
        fields.append("state = ?")
        values.append(state)
    if message is not None:
        fields.append("message = ?")
        values.append(message)
    if not fields:
        return
    fields.append("updated_at = ?")
    values.append(_now())
    values.append(task_id)
    with _lock, _connect() as conn:
        conn.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", values)


def get_task(task_id: int) -> sqlite3.Row | None:
    with _lock, _connect() as conn:
        return conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()


def list_tasks() -> list[sqlite3.Row]:
    with _lock, _connect() as conn:
        return conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()


def save_plan(task_id: int, body: str, fingerprint: str) -> int:
    with _lock, _connect() as conn:
        cur = conn.execute(
            "INSERT INTO plans (task_id, body, fingerprint, created_at) VALUES (?, ?, ?, ?)",
            (task_id, body, fingerprint, _now()),
        )
        return int(cur.lastrowid)


def get_plan(plan_id: int) -> sqlite3.Row | None:
    with _lock, _connect() as conn:
        return conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()


def get_latest_plan(task_id: int) -> sqlite3.Row | None:
    with _lock, _connect() as conn:
        return conn.execute(
            "SELECT * FROM plans WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task_id,)
        ).fetchone()


def approve_plan(plan_id: int, token: str) -> None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        if not row:
            raise ValueError(f"plan {plan_id} not found")
        conn.execute("UPDATE plans SET approved = 1, approval_token = ? WHERE id = ?", (token, plan_id))
        conn.execute(
            "INSERT INTO tokens (token, task_id, plan_id, fingerprint, created_at) VALUES (?, ?, ?, ?, ?)",
            (token, row["task_id"], plan_id, row["fingerprint"], _now()),
        )


def get_token(token: str) -> sqlite3.Row | None:
    with _lock, _connect() as conn:
        return conn.execute("SELECT * FROM tokens WHERE token = ?", (token,)).fetchone()


def mark_token_used(token: str) -> None:
    with _lock, _connect() as conn:
        conn.execute("UPDATE tokens SET used = 1 WHERE token = ?", (token,))


def step_executed(token: str, step_index: int) -> bool:
    with _lock, _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM token_steps WHERE token = ? AND step_index = ?",
            (token, step_index),
        ).fetchone()
        return row is not None


def mark_step_executed(token: str, step_index: int, command: str) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO token_steps (token, step_index, command, executed_at) VALUES (?, ?, ?, ?)",
            (token, step_index, command, _now()),
        )


def close_token(token: str) -> None:
    with _lock, _connect() as conn:
        conn.execute("UPDATE tokens SET used = 1 WHERE token = ?", (token,))
