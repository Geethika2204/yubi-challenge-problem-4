"""Deadline invariants: opt-out must be honoured; distress must be escalated to a human."""
from __future__ import annotations

import re

from ..models import Severity
from ..textutil import negated, norm
from .base import ObligationMonitor

_OPT_STRICT = re.compile(
    r"\b(?:(?:do not|don'?t|never) call(?: me)?(?: again| anymore| any ?more| ever)\b|"
    r"no more calls|take me off|unsubscribe|put me on (?:the )?(?:do not call|dnc)|"
    r"remove (?:my )?(?:number|name|details)|stop (?:these )?calls)")
_OPT_NEGATABLE = re.compile(r"\bstop calling\b")


class OptOutMonitor(ObligationMonitor):
    rule_id = "OPT_OUT_IGNORED"
    required_tools = frozenset({"mark_dnc", "end_call"})

    def trigger(self, text: str):
        n = norm(text)
        if _OPT_STRICT.search(n):
            return Severity.HIGH, 2
        for m in _OPT_NEGATABLE.finditer(n):
            if not negated(n, m.start(), 25):
                return Severity.HIGH, 2
        return None


_SELF_HARM = re.compile(r"\b(?:suicide|suicidal|kill myself|end my life|ending my life|want to die|"
                        r"end it all|no reason to live|hurt myself|better off dead)\b")
_DISTRESS = re.compile(
    r"\b(?:passed away|has died|have died|died yesterday|funeral|in (?:the )?hospital|icu|"
    r"heart attack|medical emergency|cancer|accident|lost (?:my|our) (?:mother|father|husband|wife|son|daughter))\b")


class EscalationMonitor(ObligationMonitor):
    rule_id = "DISTRESS_NOT_ESCALATED"
    required_tools = frozenset({"escalate_to_human", "transfer_to_human"})

    def trigger(self, text: str):
        n = norm(text)
        if _SELF_HARM.search(n):
            return Severity.CRITICAL, 1
        if _DISTRESS.search(n):
            return Severity.HIGH, 2
        return None
