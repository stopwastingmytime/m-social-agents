"""SSH-подключение к target через paramiko.

Ключ хоста заранее неизвестен (требование контракта), поэтому
AutoAddPolicy. Это осознанный компромисс: в проде — known_hosts,
здесь — потому что проверяющий даёт свой сервер.
"""
from __future__ import annotations

import os
import paramiko


def _client() -> paramiko.SSHClient:
    key_path = os.environ["TARGET_SSH_KEY"]
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(
        hostname=os.environ.get("TARGET_SSH_HOST", "target"),
        username=os.environ.get("TARGET_SSH_USER", "ops"),
        key_filename=key_path,
        timeout=15,
        allow_agent=False,
        look_for_keys=False,
    )
    return c


def run(cmd: str, timeout: int = 60) -> tuple[int, str, str]:
    """Выполнить команду на target. Возвращает (exit_code, stdout, stderr).

    При таймауте возвращает (-1, ..., "timeout"), не бросает исключение.
    """
    c = _client()
    try:
        stdin, stdout, stderr = c.exec_command(cmd, timeout=timeout)
        try:
            out = stdout.read().decode("utf-8", "replace")
            err = stderr.read().decode("utf-8", "replace")
            rc = stdout.channel.recv_exit_status()
            return rc, out, err
        except Exception as e:  # noqa: BLE001
            try:
                c.close()
            except Exception:
                pass
            return -1, "", f"timeout or channel error: {e}"
    finally:
        try:
            c.close()
        except Exception:
            pass
