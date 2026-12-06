"""Statistics: Wilson intervals, two-proportion z-test, percentiles, fleet regression detection."""
from __future__ import annotations

import math


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - m) / d), min(1.0, (c + m) / d))


def two_prop_p(k1: int, n1: int, k2: int, n2: int) -> float:
    """One-sided p-value that rate1 > rate2 (pooled z-test)."""
    if n1 == 0 or n2 == 0:
        return 1.0
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = (k1 / n1 - k2 / n2) / se
    return 0.5 * math.erfc(z / math.sqrt(2))


def percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    i = min(len(sorted_vals) - 1, max(0, math.ceil(q * len(sorted_vals)) - 1))
    return sorted_vals[i]


def detect_regressions(by_version: dict[str, dict[str, int]], alpha: float = 0.01) -> list[dict]:
    """by_version[v] = {"calls": n, rule: calls_with_violation, ...}.
    Flags (version, rule) whose rate is significantly higher than the REST of the fleet.
    Bonferroni-corrected over all (version, rule) tests => family-wise error <= alpha."""
    rules = sorted({r for d in by_version.values() for r in d if r != "calls"})
    tests = [(v, r) for v in by_version for r in rules]
    if not tests:
        return []
    out = []
    for v, r in tests:
        k1, n1 = by_version[v].get(r, 0), by_version[v]["calls"]
        k2 = sum(d.get(r, 0) for u, d in by_version.items() if u != v)
        n2 = sum(d["calls"] for u, d in by_version.items() if u != v)
        p = two_prop_p(k1, n1, k2, n2)
        if p < alpha / len(tests) and k1 >= 5:
            out.append({"version": v, "rule": r, "rate": k1 / n1, "fleet_rate": k2 / n2 if n2 else 0.0, "p": p})
    return sorted(out, key=lambda d: d["p"])
