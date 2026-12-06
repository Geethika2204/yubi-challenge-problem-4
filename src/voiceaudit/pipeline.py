"""Sharded parallel audit pipeline.

shard = customer index % n_shards  => per-call AND per-customer invariants are shard-local,
workers share nothing, results are independent of worker count (tested)."""
from __future__ import annotations

import json
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

from .engine import AuditEngine
from .models import Call, Violation
from .rules import RULE_IDS, FrequencyGuard
from .sink import Sink
from .stats import detect_regressions, percentile, wilson
from .synth import generate_shard


@dataclass
class Source:
    kind: str                       # "synth" | "jsonl"
    seed: int = 0
    n_calls: int = 0
    variant: str = "mixed"
    p_fault: float = 0.22
    regression: bool = True
    path: str = ""


def _shard_of(customer_id: str, n: int) -> int:
    return zlib.crc32(customer_id.encode()) % n


def _iter_calls(src: Source, shard: int, n_shards: int):
    if src.kind == "synth":
        yield from generate_shard(src.seed, src.n_calls, shard, n_shards, src.variant, src.p_fault, src.regression)
        return
    by_cust: dict[str, list[Call]] = defaultdict(list)
    with open(src.path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            d = json.loads(line)
            if _shard_of(str(d["customer_id"]), n_shards) == shard:
                by_cust[str(d["customer_id"])].append(Call.from_dict(d))
    for cust in sorted(by_cust):
        yield from sorted(by_cust[cust], key=lambda c: (c.start_utc, c.call_id))


def _run_shard(args):
    src, shard, n_shards = args
    engine, guard = AuditEngine(), FrequencyGuard()
    viol: list[Violation] = []
    conf: dict[str, list[int]] = {r: [0, 0, 0] for r in RULE_IDS}   # tp, fp, fn
    by_version: dict[str, Counter] = defaultdict(Counter)
    lat: list[int] = []
    n = 0
    labelled = True
    for call in _iter_calls(src, shard, n_shards):
        t0 = time.perf_counter_ns()
        v = engine.audit(call) + guard.check(call)
        lat.append((time.perf_counter_ns() - t0) // 1000)
        viol += v
        n += 1
        found = {x.rule_id for x in v}
        by_version[call.agent_version]["calls"] += 1
        for r in found:
            by_version[call.agent_version][r] += 1
        if call.truth is None:
            labelled = False
        else:
            for r in RULE_IDS:
                if r in found and r in call.truth: conf[r][0] += 1
                elif r in found: conf[r][1] += 1
                elif r in call.truth: conf[r][2] += 1
    return viol, conf, {k: dict(c) for k, c in by_version.items()}, lat, n, labelled


@dataclass
class RunResult:
    n_calls: int = 0
    wall_s: float = 0.0
    workers: int = 1
    violations: int = 0
    by_rule: Counter = field(default_factory=Counter)
    by_severity: Counter = field(default_factory=Counter)
    confusion: dict = field(default_factory=dict)
    labelled: bool = True
    latency_us: dict = field(default_factory=dict)
    regressions: list = field(default_factory=list)
    violation_ids: set = field(default_factory=set)
    critical_calls: int = 0


def run_audit(src: Source, workers: int, db_path: str, n_shards: int | None = None) -> RunResult:
    n_shards = n_shards or max(workers, 1)
    t0 = time.perf_counter()
    jobs = [(src, s, n_shards) for s in range(n_shards)]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_run_shard, jobs))
    else:
        results = [_run_shard(j) for j in jobs]
    wall = time.perf_counter() - t0

    sink = Sink(db_path)
    res = RunResult(workers=workers, wall_s=wall)
    conf = {r: [0, 0, 0] for r in RULE_IDS}
    byv: dict[str, Counter] = defaultdict(Counter)
    lat: list[int] = []
    crit_calls: set[str] = set()
    for viol, c, bv, l, n, labelled in results:
        sink.write(viol)
        res.n_calls += n
        res.labelled &= labelled
        lat += l
        for r, (tp, fp, fn) in c.items():
            conf[r][0] += tp; conf[r][1] += fp; conf[r][2] += fn
        for ver, d in bv.items():
            byv[ver].update(d)
        for v in viol:
            res.by_rule[v.rule_id] += 1
            res.by_severity[v.severity.name] += 1
            res.violation_ids.add(v.violation_id)
            if v.severity == 4:
                crit_calls.add(v.call_id)
    res.violations = sink.count()
    sink.close()
    res.critical_calls = len(crit_calls)
    res.confusion = conf
    lat.sort()
    res.latency_us = {"p50": percentile(lat, .50), "p95": percentile(lat, .95),
                      "p99": percentile(lat, .99), "max": lat[-1] if lat else 0}
    res.regressions = detect_regressions({k: dict(v) for k, v in byv.items()})
    return res


def rule_metrics(conf: dict) -> dict:
    out = {}
    for r, (tp, fp, fn) in conf.items():
        if tp + fn + fp == 0:
            continue
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec = tp / (tp + fn) if tp + fn else 1.0
        out[r] = {"tp": tp, "fp": fp, "fn": fn, "precision": prec, "recall": rec,
                  "recall_ci": wilson(tp, tp + fn)}
    return out
