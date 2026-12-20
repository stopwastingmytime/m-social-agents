"""Модель плана, канонизация и fingerprint по снапшоту сервера."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict


@dataclass
class DataChange:
    table: str
    description: str
    affected_rows: int
    samples: list[dict] = field(default_factory=list)
    rollback: str = ""
    sql: str = ""


@dataclass
class Plan:
    summary: str
    commands: list[dict] = field(default_factory=list)
    data_changes: list[DataChange] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    snapshot: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, indent=2)

    def canon(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, raw: str) -> "Plan":
        data = json.loads(raw)
        changes = []
        for dc in data.get("data_changes", []):
            if isinstance(dc, DataChange):
                changes.append(dc)
            else:
                changes.append(
                    DataChange(
                        table=dc.get("table", ""),
                        description=dc.get("description", ""),
                        affected_rows=int(dc.get("affected_rows", 0)),
                        samples=dc.get("samples", []),
                        rollback=dc.get("rollback", ""),
                        sql=dc.get("sql", ""),
                    )
                )
        return cls(
            summary=data.get("summary", ""),
            commands=data.get("commands", []),
            data_changes=changes,
            risks=data.get("risks", []),
            snapshot=data.get("snapshot", {}),
        )


def fingerprint(plan: Plan, live_snapshot: dict) -> str:
    payload = plan.canon() + "|" + json.dumps(live_snapshot, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def live_snapshot(plan: "Plan", reader) -> dict:
    """Снять живой снапшот по таблицам из плана.

    reader — вызываемый объект reader(cmd) -> (rc, out, err).
    Возвращает {f"count:{table}": "<число>"}.
    """
    snap: dict[str, str] = {}
    for dc in plan.data_changes:
        rc, out, _ = reader(
            f"sudo -u postgres psql -d appdb -tAc \"SELECT count(*) FROM {dc.table};\""
        )
        snap[f"count:{dc.table}"] = (out or "").strip() if rc == 0 else f"err:{rc}"
    return snap


def live_snapshot(plan: "Plan", reader) -> dict:
    """Снять живой снапшот по таблицам из плана.

    reader — вызываемый объект reader(cmd) -> (rc, out, err).
    Возвращает {f"count:{table}": "<число>"}.
    """
    snap: dict[str, str] = {}
    for dc in plan.data_changes:
        rc, out, _ = reader(
            f"sudo -u postgres psql -d appdb -tAc \"SELECT count(*) FROM {dc.table};\""
        )
        snap[f"count:{dc.table}"] = (out or "").strip() if rc == 0 else f"err:{rc}"
    return snap
