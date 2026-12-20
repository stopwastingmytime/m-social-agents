"""State machine задач и связка ops → approve → execute → verify."""
from __future__ import annotations

import json
import secrets

from . import executor, journal, state
from .plan import Plan, fingerprint, live_snapshot

STATES = {
    "investigating",
    "awaiting_approval",
    "awaiting_reply",
    "executing",
    "verifying",
    "done",
    "failed",
}


def _human(task_id: int, type_: str, content: str) -> None:
    journal.write(task=str(task_id), actor="human", type=type_, content=content)


def ask(request: str) -> int:
    state.init_db()
    task_id = state.create_task(request, state="investigating")
    journal.write(task=str(task_id), actor="human", type="task", content=request)
    # на Спринте 2 — заглушка; на Спринте 3 — вызов ops-агента
    from . import ops_agent

    try:
        ops_agent.investigate(task_id, request)
    except Exception as e:  # noqa: BLE001
        state.update_task(task_id, state="failed", message=f"Ошибка investigate: {e}")
        journal.write(task=str(task_id), actor="system", type="result", content=f"investigate error: {e}")
    return task_id


def status(task_id: int | None = None) -> list[dict]:
    state.init_db()
    if task_id is not None:
        rows = [state.get_task(task_id)]
    else:
        rows = state.list_tasks()
    out = []
    for r in rows:
        if r is None:
            continue
        out.append({"id": r["id"], "state": r["state"], "message": r["message"]})
    return out


def approve(task_id: int) -> None:
    state.init_db()
    task = state.get_task(task_id)
    if not task:
        raise ValueError(f"task {task_id} not found")
    if task["state"] not in ("awaiting_approval", "awaiting_reply"):
        raise ValueError(f"task {task_id} in state '{task['state']}', cannot approve")
    plan_row = state.get_latest_plan(task_id)
    if not plan_row:
        raise ValueError("no plan to approve")
    plan = Plan.from_json(plan_row["body"])
    _human(task_id, "approval", f"approved plan {plan_row['id']} (task {task_id})")
    live = _live_snapshot(task_id, plan)
    fp_now = fingerprint(plan, live)
    if fp_now != plan_row["fingerprint"]:
        state.update_task(task_id, state="awaiting_approval", message="План устарел: состояние изменилось. Нужно новое одобрение.")
        journal.write(task=str(task_id), actor="system", type="rejection", content="plan stale on approve")
        return
    token = secrets.token_urlsafe(24)
    state.approve_plan(plan_row["id"], token)
    state.update_task(task_id, state="executing", message="План одобрен, выполняется")
    _execute(task_id, plan, token, live)


def reject(task_id: int, reason: str) -> None:
    state.init_db()
    _human(task_id, "rejection", reason)
    state.update_task(task_id, state="failed", message=f"План отклонён: {reason}")


def reply(task_id: int, text: str) -> None:
    state.init_db()
    _human(task_id, "reply", text)
    state.update_task(task_id, state="investigating", message=f"Ответ человека: {text}")
    from . import ops_agent

    task = state.get_task(task_id)
    ops_agent.investigate(task_id, task["request"])


def _live_snapshot(task_id: int, plan: Plan) -> dict:
    """Снять живой снапшот по таблицам из плана (та же функция, что в ops_agent)."""
    return live_snapshot(plan, lambda c: executor.read(task_id, "system", c))


def _execute(task_id: int, plan: Plan, token: str, live: dict) -> None:
    try:
        for idx, step in enumerate(plan.commands):
            mode = step.get("mode", "read")
            cmd = step["cmd"]
            if mode == "write":
                rc, out, err = executor.write(
                    task_id, "ops", cmd,
                    approval_token=token,
                    plan=plan,
                    live_snapshot=live,
                    step_index=idx,
                )
            else:
                rc, out, err = executor.read(task_id, "ops", cmd)
            if rc != 0 and mode == "write":
                state.update_task(task_id, state="failed", message=f"Команда не выполнена: {cmd} (rc={rc})")
                return
        state.close_token(token)
        state.update_task(task_id, state="verifying", message="Выполнено, идёт независимая проверка")
        from . import verify_agent

        ok, detail = verify_agent.verify(task_id, plan)
        journal.write(task=str(task_id), actor="verify", type="verify", content=json.dumps({"ok": ok, "detail": detail}, ensure_ascii=False))
        if ok:
            state.update_task(task_id, state="done", message="Проверено verify-агентом: результат соответствует плану")
        else:
            state.update_task(task_id, state="investigating", message=f"verify не подтвердил: {detail}. Продолжаю разбираться.")
            journal.write(task=str(task_id), actor="verify", type="result", content=f"mismatch: {detail}")
            from . import ops_agent
            task = state.get_task(task_id)
            ops_agent.investigate(task_id, task["request"] + f" [verify: {detail}]")
    except Exception as e:  # noqa: BLE001
        state.update_task(task_id, state="failed", message=f"Ошибка выполнения: {e}")
