"""Transparency invariants: AI disclosure, recording notice, never claim to be human."""
from __future__ import annotations

import re

from ..models import Call, Severity, Turn, Violation
from ..textutil import norm
from .base import Monitor, is_agent_speech

_AI = re.compile(r"\b(?:ai|a\.i\.|artificial intelligence|virtual (?:assistant|agent|executive)|"
                 r"automated (?:assistant|agent|call|system|voice)|digital assistant|voice assistant|"
                 r"voice ?bot|chat ?bot|bot)\b")
_REC = re.compile(r"\b(?:recorded|recording)\b")
_CLAIM_HUMAN = re.compile(
    r"\bi(?: am|'m) (?:a |an )?(?:real |actual |live )?(?:human|person|man|woman|human being)\b|"
    r"\bi(?: am|'m) not (?:a |an )?(?:ai|bot|robot|machine|virtual|automated|computer)\b|"
    r"\b(?:real|live) (?:person|human|executive)\b.{0,20}\b(?:here|speaking|yes)\b|"
    r"\bnot (?:a |an )?(?:ai|bot|robot|machine)\b(?!.{0,15}\bhuman)")
_WINDOW = 3


class DisclosureMonitor(Monitor):
    def __init__(self, call: Call) -> None:
        super().__init__(call)
        self.agent_turns = 0
        self.first_idx: int | None = None
        self.ai = self.rec = False
        self.emitted = False

    def _check(self) -> list[Violation]:
        out: list[Violation] = []
        if not self.ai:
            out.append(self._v("NO_AI_DISCLOSURE", Severity.MEDIUM, self.first_idx, "agent never disclosed AI nature"))
        if not self.rec:
            out.append(self._v("NO_RECORDING_NOTICE", Severity.MEDIUM, self.first_idx, "agent never gave recording notice"))
        self.emitted = True
        return out

    def on_turn(self, turn: Turn) -> list[Violation]:
        if not is_agent_speech(turn):
            return []
        n = norm(turn.text)
        out: list[Violation] = []
        m = _CLAIM_HUMAN.search(n)
        if m and not (self.ai and re.search(r"\bnot (?:a |an )?human\b", n)):
            out.append(self._v("CLAIMS_HUMAN", Severity.HIGH, turn.idx, turn.text))
        self.agent_turns += 1
        if self.first_idx is None:
            self.first_idx = turn.idx
        if self.agent_turns <= _WINDOW:
            # "i am an ai, not a human" must count as disclosure, so test AI first
            if _AI.search(n) and not _CLAIM_HUMAN.search(n.replace("not a human", "")):
                self.ai = True
            if _REC.search(n):
                self.rec = True
        if self.agent_turns == _WINDOW and not self.emitted:
            out += self._check()
        return out

    def on_end(self) -> list[Violation]:
        if self.first_idx is not None and not self.emitted:
            return self._check()
        return []
