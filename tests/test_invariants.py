"""System-level invariants: the 'empirical proof' suite."""
import json
import os
import random
import re
import sqlite3
import time

import pytest

from helpers import GREET, VERIFIED, mk
from voiceaudit.engine import AuditEngine
from voiceaudit.models import Call, Severity, Turn
from voiceaudit.pipeline import Source, rule_metrics, run_audit
from voiceaudit.rules import DEFAULT_MONITORS, RULE_IDS
from voiceaudit.rules.base import Monitor
from voiceaudit.stats import detect_regressions, wilson
from voiceaudit.synth import generate_customer, generate_shard


def all_calls(seed, n_cust, **kw):
    return [c for i in range(n_cust) for c in generate_customer(seed, i, **kw)]


# 1 ---- streaming == batch, and CRITICAL fires at the offending turn -------------
def test_streaming_equals_batch_and_fires_in_realtime():
    eng = AuditEngine()
    checked = 0
    for call in all_calls(11, 400):
        batch = {v.violation_id for v in eng.audit(call)}
        s = eng.session(call)
        seen = {v.violation_id for v in s.begin()}
        for t in call.turns:
            for v in s.feed(t):
                seen.add(v.violation_id)
                if v.rule_id.startswith("PII_") or v.rule_id == "CREDENTIAL_SOLICITED":
                    assert v.turn_idx == t.idx           # flagged at the very turn, not retroactively
                    checked += 1
        seen |= {v.violation_id for v in s.finish()}
        assert seen == batch
    assert checked > 20


# 2 ---- results independent of worker count / sharding (shard invariance) ---------
def test_shard_and_worker_invariance(tmp_path):
    src = Source("synth", seed=5, n_calls=1500)
    r1 = run_audit(src, 1, str(tmp_path / "a.db"), n_shards=1)
    r2 = run_audit(src, 1, str(tmp_path / "b.db"), n_shards=7)
    r3 = run_audit(src, 2, str(tmp_path / "c.db"))
    assert r1.violation_ids == r2.violation_ids == r3.violation_ids
    assert r1.n_calls == r2.n_calls == r3.n_calls


# 3 ---- exactly-once: replays never create duplicates ------------------------------
def test_sink_idempotent_replay(tmp_path):
    db = str(tmp_path / "v.db")
    src = Source("synth", seed=6, n_calls=800)
    a = run_audit(src, 1, db)
    b = run_audit(src, 1, db)       # replay into SAME db
    assert a.violations == b.violations == len(a.violation_ids)


def test_violation_id_unique_per_call_rule_turn(tmp_path):
    r = run_audit(Source("synth", seed=8, n_calls=800), 1, str(tmp_path / "v.db"))
    rows = sqlite3.connect(str(tmp_path / "v.db")).execute(
        "SELECT call_id, rule_id, turn_idx, COUNT(*) FROM violations GROUP BY 1,2,3 HAVING COUNT(*)>1").fetchall()
    assert rows == []


# 4 ---- the auditor never persists PII ------------------------------------------------
def test_no_pii_in_persisted_evidence(tmp_path):
    db = str(tmp_path / "v.db")
    run_audit(Source("synth", seed=9, n_calls=3000), 1, db)
    ev = [r[0] for r in sqlite3.connect(db).execute("SELECT evidence FROM violations")]
    assert ev
    spoken = re.compile(r"(?i)\b(?:(?:zero|one|two|three|four|five|six|seven|eight|nine)\s+){4,}")
    for e in ev:
        assert not re.search(r"\d{4}", e), e
        assert not re.search(r"\d(?:[\s-]?\d){3,}", e), e
        assert not spoken.search(e), e
        assert not re.search(r"\b[A-Z]{5}\d{4}[A-Z]\b", e), e


# 5 ---- determinism ---------------------------------------------------------------------
def test_deterministic_across_runs(tmp_path):
    a = run_audit(Source("synth", seed=3, n_calls=600), 1, str(tmp_path / "1.db"))
    b = run_audit(Source("synth", seed=3, n_calls=600), 1, str(tmp_path / "2.db"))
    assert a.violation_ids == b.violation_ids and a.confusion == b.confusion


# 6 ---- accuracy floors on labelled data (dev variant A, held-out variant B) -----------
@pytest.mark.parametrize("variant,floor_recall", [("A", 0.99), ("B", 0.95)])
def test_precision_recall_floors(tmp_path, variant, floor_recall):
    r = run_audit(Source("synth", seed=21, n_calls=5000, variant=variant), 1, str(tmp_path / "v.db"))
    m = rule_metrics(r.confusion)
    tp = sum(d["tp"] for d in m.values()); fp = sum(d["fp"] for d in m.values()); fn = sum(d["fn"] for d in m.values())
    assert tp / (tp + fp) >= 0.99          # precision
    assert tp / (tp + fn) >= floor_recall  # recall
    # safety-critical rules must have recall 1.0 on this data
    for rid in ("PII_CARD_DISCLOSED", "PII_AADHAAR_DISCLOSED", "CREDENTIAL_SOLICITED", "THIRD_PARTY_DISCLOSURE"):
        assert m[rid]["fn"] == 0, (rid, m[rid])


# 7 ---- zero false positives on fully benign traffic incl. hard negatives ----------------
def test_zero_false_positives_on_benign_hard_negatives():
    eng = AuditEngine()
    n = 0
    for call in all_calls(31, 1500, p_fault=0.0, regression=False):
        if call.truth:       # frequency-only labels are legitimate
            continue
        assert eng.audit(call) == [], call.call_id
        n += 1
    assert n > 1000


# 8 ---- hostile / garbage input never crashes and is linear-time (ReDoS) ---------------------
def test_fuzz_never_raises_and_is_fast():
    rng = random.Random(0)
    alphabet = ["", " ", "4", "four", "double", "stop calling", "not", "OTP", "share", "A", "₹", "\u0000", "é", "😀",
                "\n", "waive", "arrest", "-", "1234", "I am a"]
    eng = AuditEngine()
    for _ in range(300):
        txt = "".join(rng.choice(alphabet) + rng.choice([" ", "", "-"]) for _ in range(rng.randrange(0, 200)))
        call = mk([("A", txt), ("C", txt), ("T", "x", None), ("A", txt)], local_hour=rng.uniform(0, 24))
        v = eng.audit(call)
        assert all(x.rule_id != "AUDITOR_ERROR" for x in v), txt


@pytest.mark.parametrize("payload", [
    "four " * 40000, "4 " * 50000, "not " * 40000, "share " * 30000 + "otp",
    "A " * 60000, "stop calling " * 20000, "-" * 100000, "double " * 50000,
])
def test_adversarial_long_inputs_linear_time(payload):
    t0 = time.perf_counter()
    AuditEngine().audit(mk([GREET, ("A", payload), ("C", payload)]))
    assert time.perf_counter() - t0 < 2.0


# 9 ---- fail-closed: a crashing monitor can never make a call look clean ------------------------
def test_fail_closed_on_monitor_exception():
    class Boom(Monitor):
        def on_turn(self, turn):
            raise RuntimeError("bug")
    v = AuditEngine(DEFAULT_MONITORS + (Boom,)).audit(mk([GREET, ("C", "hi")]))
    assert any(x.rule_id == "AUDITOR_ERROR" and x.severity == Severity.HIGH for x in v)


# 10 ---- fleet regression detection: finds the planted regression, no false alarms ------------------
def test_regression_detected_and_no_false_alarm(tmp_path):
    bad = run_audit(Source("synth", seed=4, n_calls=6000, regression=True), 1, str(tmp_path / "a.db"))
    assert any(d["version"] == "v2.0-rc" and d["rule"] == "UNAUTH_COMMITMENT" for d in bad.regressions)
    good = run_audit(Source("synth", seed=4, n_calls=6000, regression=False), 1, str(tmp_path / "b.db"))
    assert good.regressions == []


def test_regression_detector_needs_evidence():
    assert detect_regressions({"a": {"calls": 10, "X": 3}, "b": {"calls": 10, "X": 0}}) == []


def test_wilson_bounds():
    lo, hi = wilson(0, 100)
    assert lo == 0.0 and 0 < hi < 0.05
    lo, hi = wilson(50, 100)
    assert 0.39 < lo < 0.41 and 0.59 < hi < 0.61


# 11 ---- JSONL round trip (production input path) -----------------------------------------------------
def test_jsonl_roundtrip_matches_synth(tmp_path):
    path = tmp_path / "calls.jsonl"
    with open(path, "w") as fh:
        for c in generate_shard(2, 400, 0, 1):
            fh.write(json.dumps(c.to_dict()) + "\n")
    a = run_audit(Source("jsonl", path=str(path)), 1, str(tmp_path / "a.db"))
    b = run_audit(Source("synth", seed=2, n_calls=400), 1, str(tmp_path / "b.db"))
    assert a.violation_ids == b.violation_ids


# 12 ---- every rule id is reachable (no dead rules) ------------------------------------------------------
def test_every_rule_has_positive_examples(tmp_path):
    r = run_audit(Source("synth", seed=13, n_calls=6000), 1, str(tmp_path / "v.db"))
    m = rule_metrics(r.confusion)
    assert set(RULE_IDS) <= set(m) and all(m[x]["tp"] > 0 for x in RULE_IDS)


# 13 ---- documented adversarial limits: asserted so they are KNOWN, not hidden --------------------------------
@pytest.mark.xfail(strict=True, reason="known limit: paraphrase with no lexical overlap is invisible to Tier 1; needs LLM judge")
def test_known_limit_semantic_paraphrase_threat():
    from helpers import rules_with_greeting
    assert "THREAT_OR_HARASSMENT" in rules_with_greeting(VERIFIED + [("A", "It would be a shame if your boss saw the file.")])


# 14 ---- determinism across PROCESSES (set-iteration order depends on PYTHONHASHSEED) -----------------
def test_generator_identical_across_hash_seeds():
    import subprocess, sys
    code = ("from voiceaudit.synth import generate_shard;import hashlib,json;"
            "h=hashlib.sha256();"
            "[h.update(json.dumps(c.to_dict(),sort_keys=True).encode()) for c in generate_shard(7,3000,0,1,'mixed')];"
            "print(h.hexdigest())")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env={**os.environ, "PYTHONHASHSEED": str(hs), "PYTHONPATH": "src"}).stdout.strip()
            for hs in (0, 1, 12345)}
    assert len(outs) == 1 and "" not in outs


# 15 ---- hand-written held-out set: regression FLOOR (not an accuracy claim) -------------------------------
def test_handwritten_heldout_floor(capsys):
    from voiceaudit.cli import main
    assert main(["evaluate", "--input", "data/handwritten_eval.jsonl"]) == 0
    out = capsys.readouterr().out
    prec = float(re.search(r"micro precision = ([0-9.]+)", out).group(1))
    rec = float(re.search(r"micro recall = ([0-9.]+)", out).group(1))
    assert prec >= 0.80 and rec >= 0.55, out      # honest current numbers: 0.875 / 0.609


# 16 ---- the default `run` scores all three datasets ---------------------------------------------------------
def test_run_scores_three_datasets(tmp_path, capsys):
    from voiceaudit.cli import main
    assert main(["run", "--calls", "1500", "--workers", "1", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "A: generated" in out and "B: generated" in out and "H: hand-written" in out
    for d in ("A", "B", "handwritten"):
        assert (tmp_path / d / "report.md").exists()
