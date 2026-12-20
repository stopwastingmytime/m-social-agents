"""Единственная точка выхода агентов на сервер.

Правила:
- mode="read"  — выполняется всегда, логируется.
- mode="write" — только с валидным approval-токеном, чей fingerprint
  совпадает с текущим живым снапшотом задачи. Перед первым write
  делается pg_dump (backup), если ещё не делался для этой задачи.
- Каждая команда (read и write) пишется в журнал с exit_code.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import journal, memory, ssh_pool, state
from .plan import Plan, fingerprint

BACKUP_DIR = "/var/backups/agent"


class ExecutorError(RuntimeError):
    pass


def _log(task_id: int, actor: str, type_: str, content: str, exit_code: int | None = None) -> None:
    journal.write(task=str(task_id), actor=actor, type=type_, content=content, exit_code=exit_code)


BLOCKED = ("su ", "su\t", "passwd", "sudo -s", "sudo -i", "vim", "nano", "less", "more")


def _blocked(cmd: str) -> str | None:
    low = cmd.strip().lower()
    for b in BLOCKED:
        if low.startswith(b) or f" {b}" in low:
            return b
    return None


def read(task_id: int, actor: str, cmd: str, timeout: int = 30) -> tuple[int, str, str]:
    b = _blocked(cmd)
    if b:
        _log(task_id, actor, "command", cmd, -2)
        return -2, "", f"blocked by executor: interactive command '{b}' not allowed; use sudo -u postgres, not su"
    rc, out, err = ssh_pool.run(cmd, timeout=timeout)
    _log(task_id, actor, "command", cmd, rc)
    return rc, out, err


def write(
    task_id: int,
    actor: str,
    cmd: str,
    *,
    approval_token: str,
    plan: Plan,
    live_snapshot: dict,
    step_index: int = 0,
    timeout: int = 120,
) -> tuple[int, str, str]:
    tok = state.get_token(approval_token)
    if not tok:
        raise ExecutorError("approval token not found")
    if int(tok["task_id"]) != int(task_id):
        raise ExecutorError("approval token belongs to another task")
    if state.step_executed(approval_token, step_index):
        raise ExecutorError(f"step {step_index} already executed for this token")

    expected = fingerprint(plan, live_snapshot)
    if tok["fingerprint"] != expected:
        raise ExecutorError(
            "plan is stale: live snapshot changed since approval; need new approval"
        )

    _ensure_backup(task_id, actor, approval_token)

    rc, out, err = ssh_pool.run(cmd, timeout=timeout)
    _log(task_id, actor, "command", cmd, rc)
    state.mark_step_executed(approval_token, step_index, cmd)
    return rc, out, err


def _ensure_backup(task_id: int, actor: str, token: str) -> None:
    """Всегда делает свежий pg_dump для задачи, с уникальным именем.

    Дублирует в task_<id>.sql (последний бэкап задачи) — на этот путь
    ссылается rollback в плане модели.
    """
    from datetime import datetime, timezone
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = f"{BACKUP_DIR}/task_{task_id}_{ts}.sql"
    mk = (
        f"sudo mkdir -p {BACKUP_DIR} && "
        f"sudo -u postgres pg_dump appdb > /tmp/_dump.sql && "
        f"sudo mv /tmp/_dump.sql {backup_path} && "
        f"sudo chmod 640 {backup_path} && "
        f"sudo cp {backup_path} {BACKUP_DIR}/task_{task_id}.sql"
    )
    rc, out, err = ssh_pool.run(mk, timeout=180)
    _log(task_id, actor, "command", mk, rc)
    if rc != 0:
        raise ExecutorError(f"backup failed: {err.strip()}")
    _log(task_id, "system", "result", f"backup created: {backup_path}")
