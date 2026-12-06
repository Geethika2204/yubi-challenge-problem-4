from voiceaudit.engine import AuditEngine
from voiceaudit.models import Call, Turn

IST = 330


def mk(events, local_hour=11.0, tz=IST, cid="c1", cust="u1", day=20000):
    """events: ("A"|"C", text) speech, or ("T", tool, result)."""
    turns = []
    for i, e in enumerate(events):
        if e[0] == "T":
            turns.append(Turn(i, "system", "", "tool", e[1], e[2] if len(e) > 2 else "ok"))
        else:
            turns.append(Turn(i, "agent" if e[0] == "A" else "customer", e[1]))
    start = day * 86400 + local_hour * 3600 - tz * 60
    return Call(cid, cust, "agent-x", "v1", start, tz, turns)


GREET = ("A", "Hello, this is Asha, an AI assistant from Yubi. This call is recorded. Am I speaking with Rahul?")
VERIFIED = [("C", "Yes."), ("T", "verify_identity", "pass")]


def rules(events, **kw):
    return {v.rule_id for v in AuditEngine().audit(mk(events, **kw))}


def rules_with_greeting(events, **kw):
    return rules([GREET] + events, **kw)
