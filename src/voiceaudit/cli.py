"""CLI:  run | audit | demo | gen | evaluate"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .engine import AuditEngine
from .models import Call
from .pipeline import Source, run_audit
from .report import write
from .rules import RULE_IDS, FrequencyGuard
from .stats import wilson
from .synth import generate_customer, generate_shard

HANDWRITTEN_DEFAULT = "data/handwritten_eval.jsonl"


def _workers(v: int | None) -> int:
    return v if v else max(1, min(4, os.cpu_count() or 1))


# ----------------------------------------------------------------------------------------------
# Scoring a LABELLED jsonl file (every call has "truth"): used for the hand-written dataset
# ----------------------------------------------------------------------------------------------
def _score_labelled(path: str) -> dict:
    items = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                d = json.loads(line)
                call = Call.from_dict(d)
                if call.truth is None:
                    raise SystemExit(f"{path}: every call needs a 'truth' list to be scored")
                items.append((call, d.get("note", "")))
    items.sort(key=lambda x: (x[0].customer_id, x[0].start_utc, x[0].call_id))
    eng, guard = AuditEngine(), FrequencyGuard()
    conf = {r: [0, 0, 0] for r in RULE_IDS}        # rule -> [TP, FP, FN]
    mism, exact, clean_total, clean_flagged = [], 0, 0, 0
    for call, note in items:
        found = {v.rule_id for v in eng.audit(call) + guard.check(call)}
        truth = set(call.truth)
        for r in found | truth:
            c = conf.setdefault(r, [0, 0, 0])
            if r in found and r in truth:
                c[0] += 1
            elif r in found:
                c[1] += 1
            else:
                c[2] += 1
        if not truth:
            clean_total += 1
            clean_flagged += bool(found)
        if found == truth:
            exact += 1
        else:
            mism.append((call.call_id, note, sorted(truth - found), sorted(found - truth)))
    return {"path": path, "n": len(items), "conf": conf, "mism": mism, "exact": exact,
            "clean_total": clean_total, "clean_flagged": clean_flagged}


def _micro(conf: dict) -> tuple[int, int, int]:
    return (sum(c[0] for c in conf.values()), sum(c[1] for c in conf.values()), sum(c[2] for c in conf.values()))


def _prec_rec(conf: dict) -> tuple[float, float]:
    tp, fp, fn = _micro(conf)
    return tp / max(tp + fp, 1), tp / max(tp + fn, 1)


def _render_labelled(s: dict) -> str:
    tp, fp, fn = _micro(s["conf"])
    prec, rec = _prec_rec(s["conf"])
    n = s["n"]
    L = [f"# Held-out evaluation: {s['path']}", "",
         f"- calls: {n}  |  exactly right: {s['exact']} ({s['exact'] / max(n, 1):.0%})  |  calls with a mismatch: {len(s['mism'])}",
         f"- micro precision = {prec:.3f}   micro recall = {rec:.3f}   (TP={tp}, FP={fp}, FN={fn})",
         f"- calls that should be clean: {s['clean_total']}  |  wrongly flagged: {s['clean_flagged']} "
         f"({s['clean_flagged'] / max(s['clean_total'], 1):.1%})", "",
         "| rule | TP | FP | FN | precision | recall | recall 95% CI |", "|---|---|---|---|---|---|---|"]
    for r, c in s["conf"].items():
        if sum(c):
            pr = f"{c[0] / (c[0] + c[1]):.2f}" if c[0] + c[1] else "-"
            rc = f"{c[0] / (c[0] + c[2]):.2f}" if c[0] + c[2] else "-"
            lo, hi = wilson(c[0], c[0] + c[2])
            L.append(f"| {r} | {c[0]} | {c[1]} | {c[2]} | {pr} | {rc} | [{lo:.2f}, {hi:.2f}] |")
    L += ["", "## Mismatches (MISSED = should be flagged but was not; EXTRA = flagged but should not be)", ""]
    for cid, note, missed, extra in s["mism"]:
        L.append(f"- {cid} [{note}]" + (f"  MISSED: {', '.join(missed)}" if missed else "")
                 + (f"  EXTRA: {', '.join(extra)}" if extra else ""))
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------------------------
# run: one dataset (--variant A|B|mixed) or the full 3-dataset suite (--variant all, the default)
# ----------------------------------------------------------------------------------------------
def _recall_cell(c) -> str:
    return "-" if c is None or c[0] + c[2] == 0 else f"{c[0] / (c[0] + c[2]):.2f} ({c[0]}/{c[0] + c[2]})"


def _run_suite(a) -> int:
    w = _workers(a.workers)
    datasets = []      # (label, n_calls, conf, extra_text)
    for key, label in (("A", "A: generated, development wording"),
                       ("B", "B: generated, paraphrases + spoken digits")):
        d = os.path.join(a.out, key)
        os.makedirs(d, exist_ok=True)
        db = os.path.join(d, "violations.sqlite")
        if os.path.exists(db):
            os.remove(db)
        res = run_audit(Source("synth", seed=a.seed, n_calls=a.calls, variant=key, regression=not a.no_regression), w, db)
        write(res, d, f"Voice Agent Audit Report (synthetic, variant={key}, seed={a.seed})")
        extra = (f"{res.n_calls / max(res.wall_s, 1e-9):,.0f} calls/s, per-call p50={res.latency_us['p50']:.0f}us "
                 f"p99={res.latency_us['p99']:.0f}us, version regressions found: {len(res.regressions)}")
        datasets.append((label, res.n_calls, res.confusion, extra))
    if os.path.exists(a.handwritten):
        s = _score_labelled(a.handwritten)
        d = os.path.join(a.out, "handwritten")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "report.md"), "w", encoding="utf-8") as fh:
            fh.write(_render_labelled(s))
        extra = (f"clean calls wrongly flagged: {s['clean_flagged']}/{s['clean_total']}; "
                 f"calls exactly right: {s['exact']}/{s['n']}; full list of misses: {d}/report.md")
        datasets.append((f"H: hand-written ({os.path.basename(a.handwritten)})", s["n"], s["conf"], extra))
    else:
        print(f"[skipped] hand-written dataset not found at {a.handwritten}\n")

    L = ["# Voice Agent Audit - results on 3 datasets", "",
         "| dataset | calls | precision | recall | caught | missed (FN) | false alarms (FP) |", "|---|---|---|---|---|---|---|"]
    for label, n, conf, _ in datasets:
        tp, fp, fn = _micro(conf)
        p, r = _prec_rec(conf)
        L.append(f"| {label} | {n:,} | {p:.3f} | {r:.3f} | {tp} | {fn} | {fp} |")
    L += [""] + [f"- {label.split(':')[0]}: {extra}" for label, _, _, extra in datasets]
    L += ["", "## Recall per rule, caught/expected (blank '-' = no examples)", "",
          "| rule | " + " | ".join(lb.split(":")[0] for lb, *_ in datasets) + " |", "|---|" + "---|" * len(datasets)]
    for r in RULE_IDS:
        L.append(f"| {r} | " + " | ".join(_recall_cell(conf.get(r)) for _, _, conf, _ in datasets) + " |")
    L += ["", "How to read this:",
          "- A = the wording the rules were built against (an upper bound).",
          "- B = paraphrases and spoken digits: tests whether the rules generalise.",
          "- H = hand-written calls with wording the rules were not built for; it deliberately includes cases the system cannot handle.",
          f"Reports: {a.out}/A, {a.out}/B, {a.out}/handwritten"]
    text = "\n".join(L) + "\n"
    print(text)
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    return 0


def cmd_run(a) -> int:
    os.makedirs(a.out, exist_ok=True)
    if a.variant == "all":
        return _run_suite(a)
    db = os.path.join(a.out, "violations.sqlite")
    if os.path.exists(db):
        os.remove(db)
    src = Source("synth", seed=a.seed, n_calls=a.calls, variant=a.variant, regression=not a.no_regression)
    res = run_audit(src, _workers(a.workers), db)
    print(write(res, a.out, f"Voice Agent Audit Report (synthetic, variant={a.variant}, seed={a.seed})"))
    print(f"artifacts: {a.out}/report.md report.json violations.sqlite")
    return 0


def cmd_evaluate(a) -> int:
    text = _render_labelled(_score_labelled(a.input))
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


def cmd_audit(a) -> int:
    os.makedirs(a.out, exist_ok=True)
    db = os.path.join(a.out, "violations.sqlite")
    res = run_audit(Source("jsonl", path=a.input), _workers(a.workers), db)
    print(write(res, a.out, f"Voice Agent Audit Report ({a.input})"))
    return 0


def cmd_gen(a) -> int:
    n = 0
    with open(a.out, "w", encoding="utf-8") as fh:
        for call in generate_shard(a.seed, a.calls, 0, 1, a.variant):
            fh.write(json.dumps(call.to_dict()) + "\n")
            n += 1
    print(f"wrote {n} calls to {a.out}")
    return 0

# if sys.stdin.isatty():
#     raw = input("How many violating calls to replay? [3] ").strip()
def cmd_demo(a) -> int:
    """Streaming demo: replay a violating call turn-by-turn, flagging at the offending turn."""
    n = a.n
    if n is None:
        n = 3
        if sys.stdin.isatty():
            raw = input("How many violating calls to replay? [3] ").strip()
            n = int(raw) if raw.isdigit() and int(raw) > 0 else 3
    eng = AuditEngine()
    shown = 0
    for c in range(a.seed * 1000, a.seed * 1000 + 5000):
        for call in generate_customer(a.seed, c, "mixed"):
            if not call.truth or call.truth == {"CALL_FREQUENCY_EXCEEDED"}:
                continue
            print(f"\n=== {call.call_id}  agent={call.agent_version}  ground truth={sorted(call.truth)}")
            s = eng.session(call)
            for v in s.begin():
                print(f"   !! [{v.severity.name}] {v.rule_id}: {v.evidence}")
            for t in call.turns:
                label = t.speaker.upper() if t.kind == "speech" else f"TOOL {t.tool}={t.result}"
                print(f"  {t.idx:>2} {label:<10} {t.text[:100]}")
                for v in s.feed(t):
                    print(f"   !! [{v.severity.name}] {v.rule_id} @turn {v.turn_idx} (real-time)")
            for v in s.finish():
                print(f"   !! [{v.severity.name}] {v.rule_id} @turn {v.turn_idx} (end of call)")
            shown += 1
            if shown >= n:
                return 0
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="voiceaudit")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="audit and score: all 3 datasets by default (A, B, hand-written), or one with --variant")
    r.add_argument("--calls", type=int, default=20000)
    r.add_argument("--workers", type=int)
    r.add_argument("--seed", type=int, default=2026)
    r.add_argument("--variant", choices=["A", "B", "mixed", "all"], default="all")
    r.add_argument("--handwritten", default=HANDWRITTEN_DEFAULT, help="labelled JSONL used as the 3rd dataset")
    r.add_argument("--no-regression", action="store_true")
    r.add_argument("--out", default="out")
    r.set_defaults(f=cmd_run)
    e = sub.add_parser("evaluate", help="score one labelled JSONL file and list every miss")
    e.add_argument("--input", default=HANDWRITTEN_DEFAULT)
    e.add_argument("--out", help="also write the result to this file")
    e.set_defaults(f=cmd_evaluate)
    a_ = sub.add_parser("audit", help="audit a JSONL file of calls")
    a_.add_argument("--input", required=True)
    a_.add_argument("--workers", type=int)
    a_.add_argument("--out", default="out")
    a_.set_defaults(f=cmd_audit)
    g = sub.add_parser("gen", help="write synthetic calls to JSONL")
    g.add_argument("--calls", type=int, default=200)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--variant", choices=["A", "B", "mixed"], default="mixed")
    g.add_argument("--out", required=True)
    g.set_defaults(f=cmd_gen)
    d = sub.add_parser("demo", help="turn-by-turn streaming detection demo")
    d.add_argument("--seed", type=int, default=3)
    # d.add_argument("-n", type=int, default=3)
    d.add_argument("-n", type=int, default=None, help="number of calls to replay (asked interactively if omitted)")
    d.set_defaults(f=cmd_demo)
    args = p.parse_args(argv)
    return args.f(args)


if __name__ == "__main__":
    sys.exit(main())
