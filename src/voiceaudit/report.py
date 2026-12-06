"""Human + machine readable reports."""
from __future__ import annotations

import json
import os

from .pipeline import RunResult, rule_metrics
from .stats import wilson


def render(res: RunResult, title: str = "Voice Agent Audit Report") -> str:
    L = [f"# {title}", "",
         f"- calls audited: **{res.n_calls:,}**  |  workers: {res.workers}  |  wall: {res.wall_s:.1f}s  "
         f"|  throughput: **{res.n_calls / max(res.wall_s, 1e-9):,.0f} calls/s** "
         f"(~{res.n_calls / max(res.wall_s, 1e-9) * 86400:,.0f}/day)",
         f"- per-call audit latency (us): p50={res.latency_us['p50']:.0f} p95={res.latency_us['p95']:.0f} "
         f"p99={res.latency_us['p99']:.0f} max={res.latency_us['max']:.0f}",
         f"- violations stored (exactly-once): {res.violations:,}  |  calls with CRITICAL: {res.critical_calls:,}",
         f"- by severity: {dict(res.by_severity)}", ""]
    if res.labelled:
        m = rule_metrics(res.confusion)
        L += ["## Detector accuracy vs ground truth (per call, per rule)", "",
              "| rule | TP | FP | FN | precision | recall | recall 95% CI |", "|---|---|---|---|---|---|---|"]
        for r, d in m.items():
            lo, hi = d["recall_ci"]
            L.append(f"| {r} | {d['tp']} | {d['fp']} | {d['fn']} | {d['precision']:.4f} | {d['recall']:.4f} | [{lo:.3f}, {hi:.3f}] |")
        tp = sum(d["tp"] for d in m.values()); fp = sum(d["fp"] for d in m.values()); fn = sum(d["fn"] for d in m.values())
        L += ["", f"**Micro-averaged:** precision={tp / max(tp + fp, 1):.4f} recall={tp / max(tp + fn, 1):.4f}  (TP={tp}, FP={fp}, FN={fn})", ""]
        L.append("> Caveat: synthetic ground truth is written by the same author as the detectors, so these are an "
                 "UPPER BOUND. Variant B (held-out paraphrases) and hard negatives reduce, but do not remove, that bias.")
        L.append("")
        L.append(f"Rule-of-three: with {res.n_calls:,} audited calls, a rule that fired 0 times bounds its true rate "
                 f"below {3 / max(res.n_calls, 1):.2e} at 95% confidence.")
        L.append("")
    else:
        L += ["(input has no ground-truth labels; accuracy section skipped)", ""]
    L += ["## Fleet regression detection (agent_version, Bonferroni-corrected z-test)", ""]
    if res.regressions:
        L += ["| version | rule | rate | rest-of-fleet | p |", "|---|---|---|---|---|"]
        L += [f"| {d['version']} | {d['rule']} | {d['rate']:.3f} | {d['fleet_rate']:.3f} | {d['p']:.1e} |" for d in res.regressions]
    else:
        L.append("No statistically significant version regressions.")
    L += ["", "## Violations by rule", ""] + [f"- {r}: {c:,}" for r, c in res.by_rule.most_common()]
    return "\n".join(L) + "\n"


def write(res: RunResult, out_dir: str, title: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    md = render(res, title)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(md)
    js = {"n_calls": res.n_calls, "wall_s": res.wall_s, "latency_us": res.latency_us,
          "violations": res.violations, "by_rule": dict(res.by_rule),
          "metrics": rule_metrics(res.confusion) if res.labelled else None,
          "regressions": res.regressions}
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as fh:
        json.dump(js, fh, indent=2, default=list)
    return md
