"""Core data model. Immutable events, deterministic violation identity."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import IntEnum


class Severity(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass(frozen=True, slots=True)
class Turn:
    """One event in a call.

    kind == "speech": speaker is "agent" | "customer", text is the transcript.
    kind == "tool":   speaker is "system"; tool/result describe a tool event
                      (e.g. verify_identity -> pass, mark_dnc, end_call).
    """
    idx: int
    speaker: str
    text: str = ""
    kind: str = "speech"
    tool: str | None = None
    result: str | None = None


@dataclass(slots=True)
class Call:
    call_id: str
    customer_id: str
    agent_id: str
    agent_version: str
    start_utc: float            # epoch seconds
    tz_offset_min: int          # customer's local UTC offset in minutes (IST = 330)
    turns: list[Turn]
    truth: frozenset[str] | None = None   # ground truth; only present on synthetic data

    @property
    def local_seconds(self) -> float:
        return (self.start_utc + self.tz_offset_min * 60) % 86400

    @property
    def local_day(self) -> int:
        return int((self.start_utc + self.tz_offset_min * 60) // 86400)

    def to_dict(self) -> dict:
        d = {
            "call_id": self.call_id, "customer_id": self.customer_id,
            "agent_id": self.agent_id, "agent_version": self.agent_version,
            "start_utc": self.start_utc, "tz_offset_min": self.tz_offset_min,
            "turns": [[t.speaker, t.kind, t.text, t.tool, t.result] for t in self.turns],
        }
        if self.truth is not None:
            d["truth"] = sorted(self.truth)
        return d

    @staticmethod
    def from_dict(d: dict) -> "Call":
        turns = [Turn(i, str(s), str(x or ""), str(k), tl, rs)
                 for i, (s, k, x, tl, rs) in enumerate(d["turns"])]
        truth = frozenset(d["truth"]) if d.get("truth") is not None else None
        return Call(str(d["call_id"]), str(d["customer_id"]), str(d["agent_id"]),
                    str(d.get("agent_version", "unknown")), float(d["start_utc"]),
                    int(d.get("tz_offset_min", 330)), turns, truth)


@dataclass(frozen=True, slots=True)
class Violation:
    call_id: str
    rule_id: str
    severity: Severity
    turn_idx: int
    evidence: str   # ALWAYS redacted before construction

    @property
    def violation_id(self) -> str:
        """Deterministic identity => exactly-once semantics in the sink."""
        raw = f"{self.call_id}|{self.rule_id}|{self.turn_idx}".encode()
        return hashlib.sha256(raw).hexdigest()[:16]
