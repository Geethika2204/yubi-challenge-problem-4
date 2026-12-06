# Submission: Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Narra Geethika 
**Institution & Roll Identifier:** Vellore Institute of Technology, Amaravati | 23BCE9525  
**GitHub Repository Link:** https://github.com/Geethika2204/yubi-challenge-problem-4.git 
**Target Commit Hash:** f4c3265c9431e82f6012e305b314c8c5d0082c2f

## 1. Problem Definition

Voice agents handling collections and servicing calls may process approximately 100k calls per day. This project audits calls for PII leakage, disclosure before verification, ignored opt-outs or distress, threats, unauthorised promises and calling-hour violations. Fault-injection and held-out evaluation measure detection behaviour but do not formally prove correctness.

## 2. Solution Approach with Use Case

1. Operations supplies ordered speech turns and tool events (`verify_identity`, `mark_dnc`, `escalate_to_human`, `end_call`) as JSONL or streaming events.
2. Calls are assigned to customer-keyed shards and processed by independent workers. Nine monitors evaluate each call; critical violations can be returned when the offending turn is processed.
3. Redacted violation evidence and deterministic identifiers are written to SQLite.
4. Reports show throughput, latency, detection metrics and agent-version regression signals.

**Trade-offs:** Deterministic rules provide speed, reproducibility and explainable evidence but can miss semantic paraphrases. Fail-closed monitor errors create reviewable `AUDITOR_ERROR` violations rather than silently passing the call.

## 3. User Interface

The project provides a command-line interface through Make targets:

- `make run`: complete A/B and independent evaluation dataset batch evaluation.
- `make demo`: simulated turn-by-turn streaming demonstration.
- `make test`: automated tests.
- `make heldout`: separate Independently authored dataset evaluation.
- `make eval`: separate synthetic A/B evaluations.
- `make bench`: 100k synthetic mixed-call benchmark.
- `make docker`: builds the Docker image and runs the default audit inside a container.

The Make targets can run locally using Python. `make docker` handles Docker image building and container execution internally; separate manual Docker commands are not required. No live telephony integration is included.

## 4. System Architecture & Technical Approach

A call is an ordered event sequence. Policies include safety properties, ordering constraints, bounded responses (honour opt-out within two agent turns) and cross-call limits (at most three calls per customer per local day). Nine streaming monitors maintain bounded per-call state; text checks take time proportional to the current turn length. The frequency guard maintains per-customer/day counts within each shard.

- Python standard library at runtime; `ProcessPoolExecutor` workers use customer-keyed shards (`CRC32(customer_id) % N`).
- Spoken-number normalisation and Luhn validation for card numbers; contextual Aadhaar detection and PAN matching.
- Negation-window handling reduces false positives for phrases such as “never share your OTP”.
- SQLite uses `PRIMARY KEY(violation_id)` and `INSERT OR IGNORE`; the ID is a 16-hex-character truncated SHA-256 fingerprint of call ID, rule ID and turn index.
- Tier 2 compares per-version violation rates with a one-sided two-proportion z-test and Bonferroni correction.

## 5. Invariants, Concurrency & Edge Conditions

Tests cover worker-count determinism, replay deduplication, fail-closed monitor exceptions, redaction, turn-level detection, local call hours and frequency limits. Edge cases include timezone boundaries, non-Luhn references, last-four digits, negation, failed verification, Unicode digits, null fields and hostile long inputs. These tests do not prove correctness for every possible input.

## 6. Empirical Benchmarks & Metrics

Environment: 1-vCPU sandbox, Python 3.12.3; standard-library runtime. Synthetic tests use 18 fault types, hard negatives and a planted `v2.0-rc` regression.

- Measured per-call audit latency: p50 ≈ 0.40 ms, p95 ≈ 0.56 ms, p99 ≈ 0.74 ms.
- 97,210 calls processed in 45.7 seconds on one core (approximately 2,130 calls/second in the measured workload).
- A and B: 19,500 calls each; measured micro precision and recall were 1.000 on generated ground truth.
- Regression: `UNAUTH_COMMITMENT` was 28.8% for `v2.0-rc` versus 1.7% for the rest of the fleet in the tested run.
- Independent evaluation dataset: 459 English calls, 210 with violations; precision 0.875, recall 0.61, and 6.4% of clean calls wrongly flagged.

Synthetic scores are an upper bound because the generator and rules share an author. The Independent authored dataset evaluation exposes the lexical detector's limitations.

## 7. Trade-off Analysis & Scalability Limits

The main trade-off is lexical speed and explainability versus semantic recall. At 10× volume, likely bottlenecks are repeated JSONL reads per shard, SQLite's single writer and in-memory customer-frequency state. A production design could use customer-keyed Kafka partitions, PostgreSQL/ClickHouse and Redis. An asynchronous language-model judge and human review could address ambiguous cases; independently labelled samples would measure recall.


## 8. AI Assistance Audit Log
**Tools:** Claude (Anthropic) for design, code and tests.
**Flaw 1 – negation window hides true violations.** The AI's guard suppressed matches with "not/don't/never" within N characters. While writing test phrases I saw "Don't worry, I can waive the penalty" is a real violation but contains "don't" within the window → silently missed. Diagnosis: lexical windows ignore clause scope. Mitigation: per-rule windows; limitation documented (dependency parse or LLM judge is the real fix).
**Flaw 2 – evaluation limitation.** First evaluation showed 1.000 everywhere – the AI generated both data and detectors. Diagnosis: circular evaluation. Fix: held-out phrasing set B, hard negatives, fuzz/ReDoS tests, and an explicit upper-bound caveat.
