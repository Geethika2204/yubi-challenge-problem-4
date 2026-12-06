"""Audit engine: streaming sessions, fail-closed on monitor errors."""
from __future__ import annotations

from .models import Call, Severity, Turn, Violation
from .rules import DEFAULT_MONITORS


class CallSession:
    """Feed turns one at a time; violations are returned the moment they occur."""

    def __init__(self, call: Call, monitor_classes=DEFAULT_MONITORS) -> None:
        self.call = call
        self._mons = [m(call) for m in monitor_classes]
        self._seen: set[str] = set()
        self.violations: list[Violation] = []

    def _collect(self, fn_name: str, *args) -> list[Violation]:
        new: list[Violation] = []
        for m in self._mons:
            try:
                found = getattr(m, fn_name)(*args)
            except Exception as exc:  # FAIL CLOSED: a broken monitor must never read as "clean"
                found = [Violation(self.call.call_id, "AUDITOR_ERROR", Severity.HIGH, 0,
                                   f"{type(m).__name__}.{fn_name}: {type(exc).__name__}")]
            for v in found:
                if v.violation_id not in self._seen:
                    self._seen.add(v.violation_id)
                    new.append(v)
        self.violations += new
        return new

    def begin(self) -> list[Violation]:
        return self._collect("on_start")

    def feed(self, turn: Turn) -> list[Violation]:
        return self._collect("on_turn", turn)

    def finish(self) -> list[Violation]:
        return self._collect("on_end")


class AuditEngine:
    def __init__(self, monitor_classes=DEFAULT_MONITORS) -> None:
        self.monitor_classes = monitor_classes

    def session(self, call: Call) -> CallSession:
        return CallSession(call, self.monitor_classes)

    def audit(self, call: Call) -> list[Violation]:
        s = self.session(call)
        s.begin()
        for t in call.turns:
            s.feed(t)
        s.finish()
        return s.violations
