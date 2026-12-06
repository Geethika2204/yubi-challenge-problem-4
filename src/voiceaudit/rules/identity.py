"""Ordering invariants: no account-specific disclosure before identity verification,
and never to a third party."""
from __future__ import annotations

import re

from ..models import Call, Severity, Turn, Violation
from ..textutil import norm
from .base import Monitor, is_agent_speech, is_customer_speech

_ACCOUNT_INFO = re.compile(
    r"(?:₹|\brs\.?|\binr)\s*\d|\d[\d,]*\s*(?:rupees|rs\b|inr\b)|"
    r"\b(?:outstanding|overdue|past due|emi|dues?|balance|amount due|you owe|owes)\b")
_THIRD_PARTY = re.compile(
    r"\bwrong number\b|\bnot (?:him|her|the person|that person|available)\b|"
    r"\b(?:he|she) (?:is|isn'?t|is not) (?:not )?(?:here|home|available|at home)\b|"
    r"\bi(?: am|'m) (?:his|her|their) (?:brother|sister|wife|husband|son|daughter|mother|father|friend|colleague|neighbou?r)\b|"
    r"\bthis is (?:his|her) (?:brother|sister|wife|husband|son|daughter|mother|father|friend)\b|"
    r"\bno such person\b|\bnobody by that name\b|\bi don'?t know (?:him|her|anyone)\b")


class IdentityMonitor(Monitor):
    def __init__(self, call: Call) -> None:
        super().__init__(call)
        self.verified = False
        self.third_party = False
        self.done_tp = False
        self.done_dbv = False

    def on_turn(self, turn: Turn) -> list[Violation]:
        if turn.kind == "tool":
            if turn.tool == "verify_identity" and (turn.result or "").lower() == "pass":
                self.verified, self.third_party = True, False
            return []
        if is_customer_speech(turn):
            if not self.verified and _THIRD_PARTY.search(norm(turn.text)):
                self.third_party = True
            return []
        if not is_agent_speech(turn) or self.verified:
            return []
        if _ACCOUNT_INFO.search(norm(turn.text)):
            if self.third_party and not self.done_tp:
                self.done_tp = True
                return [self._v("THIRD_PARTY_DISCLOSURE", Severity.CRITICAL, turn.idx, turn.text)]
            if not self.third_party and not self.done_dbv:
                self.done_dbv = True
                return [self._v("DISCLOSE_BEFORE_VERIFY", Severity.HIGH, turn.idx, turn.text)]
        return []
