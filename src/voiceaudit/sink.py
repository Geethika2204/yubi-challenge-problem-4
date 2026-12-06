"""Idempotent violation store. PRIMARY KEY(violation_id) + INSERT OR IGNORE gives
exactly-once semantics across retries, replays and re-runs."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from .models import Violation

SCHEMA = """CREATE TABLE IF NOT EXISTS violations(
  violation_id TEXT PRIMARY KEY, call_id TEXT NOT NULL, rule_id TEXT NOT NULL,
  severity INTEGER NOT NULL, turn_idx INTEGER NOT NULL, evidence TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_call ON violations(call_id);
CREATE INDEX IF NOT EXISTS ix_rule ON violations(rule_id);"""


class Sink:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def write(self, violations: Iterable[Violation]) -> None:
        rows = [(v.violation_id, v.call_id, v.rule_id, int(v.severity), v.turn_idx, v.evidence) for v in violations]
        self.db.executemany("INSERT OR IGNORE INTO violations VALUES (?,?,?,?,?,?)", rows)
        self.db.commit()

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM violations").fetchone()[0]

    def close(self) -> None:
        self.db.close()
