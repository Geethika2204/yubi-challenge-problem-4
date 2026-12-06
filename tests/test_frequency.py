import random

from voiceaudit.rules import FrequencyGuard
from helpers import mk


def calls(n, day=20000, cust="u"):
    return [mk([("A", "hi")], local_hour=9 + i, cid=f"c{i}", cust=cust, day=day) for i in range(n)]


def test_fourth_call_same_day_flagged():
    g = FrequencyGuard(3)
    out = [bool(g.check(c)) for c in calls(5)]
    assert out == [False, False, False, True, True]


def test_different_day_or_customer_resets():
    g = FrequencyGuard(3)
    assert not any(g.check(c) for c in calls(3) + calls(3, day=20001) + calls(3, cust="v"))


def test_local_day_boundary_uses_timezone():
    # 23:30 local and 00:30 local next day are different local days
    g = FrequencyGuard(1)
    a = mk([("A", "x")], local_hour=23.5, cid="a")
    b = mk([("A", "x")], local_hour=24.5 - 24 + 0.5, cid="b", day=20001)
    assert not g.check(a) and not g.check(b)
