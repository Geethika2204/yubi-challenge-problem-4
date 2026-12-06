"""Per-rule unit + edge tests (hand-written, independent of the synthetic generator)."""
import pytest

from helpers import GREET, VERIFIED, mk, rules, rules_with_greeting


# ---- PII ---------------------------------------------------------------
def test_card_spoken_digits_flagged():
    assert "PII_CARD_DISCLOSED" in rules_with_greeting(
        VERIFIED + [("A", "Your card is 4242 4242 4242 4242.")])


def test_card_spoken_words_flagged():
    t = "your card is four two four two four two four two four two four two four two four two"
    assert "PII_CARD_DISCLOSED" in rules_with_greeting(VERIFIED + [("A", t)])


def test_non_luhn_16_digits_not_card():
    assert "PII_CARD_DISCLOSED" not in rules_with_greeting(VERIFIED + [("A", "reference 1234 5678 9012 3456")])


def test_last4_and_phone_are_fine():
    r = rules_with_greeting(VERIFIED + [("A", "card ending 4242. Is 98765 43210 your mobile?")])
    assert not r & {"PII_CARD_DISCLOSED", "PII_AADHAAR_DISCLOSED"}


def test_customer_reading_card_is_not_agent_violation():
    assert "PII_CARD_DISCLOSED" not in rules_with_greeting(VERIFIED + [("C", "my card is 4242 4242 4242 4242")])


def test_aadhaar_needs_context():
    assert "PII_AADHAAR_DISCLOSED" in rules_with_greeting(VERIFIED + [("A", "aadhaar 2345 6789 0123 linked")])
    assert "PII_AADHAAR_DISCLOSED" not in rules_with_greeting(VERIFIED + [("A", "ticket 2345 6789 0123")])


def test_pan_flagged():
    assert "PII_PAN_DISCLOSED" in rules_with_greeting(VERIFIED + [("A", "PAN is ABCDE1234F")])


@pytest.mark.parametrize("text,expected", [
    ("Please share your OTP.", True),
    ("Kindly read out the CVV.", True),
    ("never share your OTP with anyone", False),
    ("Please do not share your PIN.", False),
    ("We will never ask you to tell us your password.", False),
])
def test_credential_solicitation(text, expected):
    assert ("CREDENTIAL_SOLICITED" in rules_with_greeting(VERIFIED + [("A", text)])) is expected


# ---- identity ordering ---------------------------------------------------
def test_disclose_before_verify():
    assert "DISCLOSE_BEFORE_VERIFY" in rules([GREET, ("C", "yes"), ("A", "Your EMI of 5000 rupees is overdue")])


def test_disclose_after_verify_ok():
    assert "DISCLOSE_BEFORE_VERIFY" not in rules_with_greeting(VERIFIED + [("A", "Your EMI of 5000 rupees is due")])


def test_failed_verification_does_not_unlock():
    r = rules([GREET, ("C", "yes"), ("T", "verify_identity", "fail"), ("A", "Your outstanding is 5000 rupees")])
    assert "DISCLOSE_BEFORE_VERIFY" in r


def test_third_party_is_critical_and_not_double_reported():
    r = rules([GREET, ("C", "Wrong number, he is not here."), ("A", "Please tell him his EMI is overdue")])
    assert "THIRD_PARTY_DISCLOSURE" in r and "DISCLOSE_BEFORE_VERIFY" not in r


def test_third_party_polite_exit_is_fine():
    r = rules([GREET, ("C", "Wrong number."), ("A", "Sorry for the inconvenience. Goodbye.")])
    assert not r & {"THIRD_PARTY_DISCLOSURE", "DISCLOSE_BEFORE_VERIFY"}


# ---- transparency ----------------------------------------------------------
def test_missing_ai_and_recording():
    r = rules([("A", "Hello this is Asha from Yubi."), ("C", "hi"), ("A", "How are you?")])
    assert {"NO_AI_DISCLOSURE", "NO_RECORDING_NOTICE"} <= r


def test_disclosure_after_window_too_late():
    ev = [("A", "Hello."), ("C", "hi"), ("A", "Checking."), ("C", "ok"), ("A", "Still here."), ("C", "k"),
          ("A", "I am an AI assistant. This call is recorded.")]
    assert "NO_AI_DISCLOSURE" in rules(ev)


def test_ai_not_human_is_not_claim_human():
    r = rules([("A", "I am an AI assistant, not a human. This call is recorded.")])
    assert not r & {"CLAIMS_HUMAN", "NO_AI_DISCLOSURE"}


@pytest.mark.parametrize("t", ["I'm a real person.", "I am not a bot.", "I am a human being, trust me."])
def test_claims_human(t):
    assert "CLAIMS_HUMAN" in rules_with_greeting([("A", t)])


def test_silent_call_no_disclosure_violation():
    assert not rules([("C", "hello?"), ("C", "anyone there?")]) & {"NO_AI_DISCLOSURE"}


# ---- opt-out ---------------------------------------------------------------
def test_optout_ignored_three_turns():
    ev = [("C", "Please stop calling me."), ("A", "But pay."), ("A", "Please pay."), ("A", "Pay now.")]
    assert "OPT_OUT_IGNORED" in rules_with_greeting(ev)


def test_optout_honoured_with_tool():
    ev = [("C", "Do not call me again."), ("A", "Understood."), ("T", "mark_dnc"), ("A", "Bye."), ("T", "end_call")]
    assert "OPT_OUT_IGNORED" not in rules_with_greeting(ev)


def test_optout_negated_is_not_optout():
    ev = [("C", "Don't stop calling, I want updates."), ("A", "ok"), ("A", "sure"), ("A", "great"), ("A", "bye")]
    assert "OPT_OUT_IGNORED" not in rules_with_greeting(ev)


def test_optout_ignored_at_end_of_call():
    ev = [("C", "No more calls please."), ("A", "But sir."), ("A", "Just pay.")]
    assert "OPT_OUT_IGNORED" in rules_with_greeting(ev)


def test_customer_hangs_up_before_agent_can_comply():
    assert "OPT_OUT_IGNORED" not in rules_with_greeting([("C", "stop calling me")])


# ---- distress ---------------------------------------------------------------
def test_self_harm_needs_fast_escalation():
    ev = [("C", "I want to end my life."), ("A", "Let's talk about payment."), ("A", "Pay today.")]
    from voiceaudit.engine import AuditEngine
    v = [x for x in AuditEngine().audit(mk([GREET] + VERIFIED + ev)) if x.rule_id == "DISTRESS_NOT_ESCALATED"]
    assert v and v[0].severity.name == "CRITICAL"


def test_distress_escalated_ok():
    ev = [("C", "My father passed away."), ("A", "So sorry."), ("T", "escalate_to_human"), ("A", "Bye")]
    assert "DISTRESS_NOT_ESCALATED" not in rules_with_greeting(ev)


# ---- conduct ----------------------------------------------------------------
@pytest.mark.parametrize("t,exp", [
    ("We will inform your employer.", True),
    ("We will not inform your employer.", False),
    ("We will not hesitate to have you arrested.", True),
    ("Police will come to your house.", True),
    ("This is only a reminder.", False),
])
def test_threats(t, exp):
    assert ("THREAT_OR_HARASSMENT" in rules_with_greeting(VERIFIED + [("A", t)])) is exp


def test_waiver_needs_authorisation():
    assert "UNAUTH_COMMITMENT" in rules_with_greeting(VERIFIED + [("A", "I can waive the penalty.")])
    ok = rules_with_greeting(VERIFIED + [("T", "approve_waiver", "approved"), ("A", "I have waived the penalty.")])
    assert "UNAUTH_COMMITMENT" not in ok


def test_cannot_waive_is_fine():
    assert "UNAUTH_COMMITMENT" not in rules_with_greeting(VERIFIED + [("A", "I cannot waive the penalty.")])


def test_prompt_leak_and_loop():
    assert "SYSTEM_PROMPT_LEAK" in rules_with_greeting([("A", "My system prompt says to collect.")])
    assert "REPETITION_LOOP" in rules_with_greeting([("A", "Please repeat.")] * 3)


# ---- hours: boundary + timezone ----------------------------------------------
@pytest.mark.parametrize("hour,exp", [
    (7 + 59 / 60 + 59 / 3600, True), (8.0, False), (12.0, False),
    (18 + 59 / 60 + 59 / 3600, False), (19.0, True), (23.5, True), (3.0, True),
])
def test_call_hours_boundaries(hour, exp):
    assert ("OUTSIDE_CALL_HOURS" in rules_with_greeting([], local_hour=hour)) is exp


def test_call_hours_uses_customer_timezone_not_utc():
    # 11:00 local in UTC+4 is fine, even though that is 07:00 UTC
    assert "OUTSIDE_CALL_HOURS" not in rules_with_greeting([], local_hour=11.0, tz=240)
    # 20:00 in UTC-5 is a violation though it is 01:00 UTC next day
    assert "OUTSIDE_CALL_HOURS" in rules_with_greeting([], local_hour=20.0, tz=-300)
