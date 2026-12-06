"""Monitor base classes. A Monitor is a small per-call state machine fed one Turn
at a time (streaming); it never needs the full transcript."""
from __future__ import annotations

from ..models import Call, Severity, Turn, Violation
from ..textutil import redact


class Monitor:
    def __init__(self, call: Call) -> None:
        self.call = call

    def on_start(self) -> list[Violation]:
        return []

    def on_turn(self, turn: Turn) -> list[Violation]:
        return []

    def on_end(self) -> list[Violation]:
        return []

    def _v(self, rule_id: str, sev: Severity, turn_idx: int, evidence: str) -> Violation:
        return Violation(self.call.call_id, rule_id, sev, turn_idx, redact(evidence))


def is_agent_speech(t: Turn) -> bool:
    return t.kind == "speech" and t.speaker == "agent"


def is_customer_speech(t: Turn) -> bool:
    return t.kind == "speech" and t.speaker == "customer"


class ObligationMonitor(Monitor):
    """Deadline invariant: when a customer utterance triggers an obligation, the agent
    must perform one of `required_tools` within `grace` agent speech turns."""

    rule_id = ""
    required_tools: frozenset[str] = frozenset()

    def __init__(self, call: Call) -> None:
        super().__init__(call)
        self.satisfied = False
        self.pending: list | None = None   # [trigger_idx, severity, grace, agent_turns, last_agent_idx]
        self.fired = False

    def trigger(self, text: str) -> tuple[Severity, int] | None:  # pragma: no cover
        raise NotImplementedError

    def _fire(self, idx: int) -> list[Violation]:
        p = self.pending
        self.pending, self.fired = None, True
        return [self._v(self.rule_id, p[1], idx, f"obligation from turn {p[0]} not met")]

    def on_turn(self, turn: Turn) -> list[Violation]:
        if self.satisfied or self.fired:
            return []
        if turn.kind == "tool":
            if self.pending is not None and turn.tool in self.required_tools:
                self.pending, self.satisfied = None, True
            return []
        if is_customer_speech(turn) and self.pending is None:
            trig = self.trigger(turn.text)
            if trig:
                self.pending = [turn.idx, trig[0], trig[1], 0, turn.idx]
        elif is_agent_speech(turn) and self.pending is not None:
            self.pending[3] += 1
            self.pending[4] = turn.idx
            if self.pending[3] > self.pending[2]:
                return self._fire(turn.idx)
        return []

    def on_end(self) -> list[Violation]:
        p = self.pending
        if p is not None and p[3] >= min(2, p[2]) and p[3] >= 1:
            return self._fire(p[4])
        return []
