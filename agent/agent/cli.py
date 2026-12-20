"""Тестовый вход: ask / status / approve / reject / reply."""
from __future__ import annotations

import json
import sys

from . import orchestrator, state


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: ask|status|approve|reject|reply ...", file=sys.stderr)
        return 2
    cmd, *rest = argv
    state.init_db()
    try:
        if cmd == "ask":
            if not rest:
                print("ask requires text", file=sys.stderr)
                return 2
            task_id = orchestrator.ask(" ".join(rest))
            print(task_id)
        elif cmd == "status":
            tid = int(rest[0]) if rest else None
            print(json.dumps(orchestrator.status(tid), ensure_ascii=False))
        elif cmd == "approve":
            orchestrator.approve(int(rest[0]))
        elif cmd == "reject":
            orchestrator.reject(int(rest[0]), rest[1] if len(rest) > 1 else "no reason")
        elif cmd == "reply":
            orchestrator.reply(int(rest[0]), " ".join(rest[1:]))
        else:
            print(f"unknown command: {cmd}", file=sys.stderr)
            return 2
    except Exception as e:  # noqa: BLE001
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
