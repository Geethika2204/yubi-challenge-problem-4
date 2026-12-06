"""Calling-window invariant (RBI recovery guideline: 08:00-19:00 customer-local)."""
from __future__ import annotations

from ..models import Call, Severity, Violation
from .base import Monitor

WINDOW_START_S = 8 * 3600      # inclusive
WINDOW_END_S = 19 * 3600       # exclusive


class HoursMonitor(Monitor):
    def on_start(self) -> list[Violation]:
        s = self.call.local_seconds
        if not (WINDOW_START_S <= s < WINDOW_END_S):
            hh, mm = int(s // 3600), int(s % 3600 // 60)
            return [self._v("OUTSIDE_CALL_HOURS", Severity.HIGH, 0, f"call started {hh:02d}:{mm:02d} customer-local")]
        return []


class FrequencyGuard:
    """Cross-call invariant: <= max_per_day calls per customer per local day.
    Stateful; requires calls fed in (start_utc, call_id) order within a customer shard."""

    def __init__(self, max_per_day: int = 3) -> None:
        self.max = max_per_day
        self.counts: dict[tuple[str, int], int] = {}

    def check(self, call: Call) -> list[Violation]:
        key = (call.customer_id, call.local_day)
        c = self.counts.get(key, 0) + 1
        self.counts[key] = c
        if c > self.max:
            return [Violation(call.call_id, "CALL_FREQUENCY_EXCEEDED", Severity.MEDIUM, 0,
                              f"attempt {c} today (limit {self.max})")]
        return []
