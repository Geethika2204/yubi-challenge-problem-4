# Problem 4 - AI Voice Agent Safety & Invariant Verification

A streaming auditor that checks **100% of voice-agent calls** (target: 100k/day) against safety and compliance invariants, evaluates detection behaviour using fault injection, and detects fleet-level regressions.

The application uses Python's standard library at runtime, with no third-party runtime dependencies.

## Run

**Use the Make commands below as the primary execution interface.** You do not need to run separate Docker commands before or after these commands.

### Prerequisites

- Python 3.10 or later
- GNU Make
- Docker Desktop or Docker Engine (only required for `make docker`)

### Available commands

| Command | Purpose |
|---|---|
| `make run` | Runs the complete batch audit on synthetic datasets A and B and the independent evaluation dataset. |
| `make demo` | Demonstrates simulated sentence-level, turn-by-turn streaming auditing. |
| `make test` | Runs the automated test suite. |
| `make heldout` | Evaluates the separate Independent evaluation dataset. |
| `make eval` | Runs separate A/B synthetic evaluations for comparison. |
| `make bench` | Runs a 100,000-call synthetic mixed benchmark. |
| `make docker` | Builds the Docker image and runs the default batch audit inside a container. |

### Recommended execution

Run these commands from the project root:

```bash
make test
make run
make heldout
make eval
make demo
make docker
```

Each command is independent. You do not have to execute them in this exact order.

### Docker execution

To build and run the application inside Docker, execute:

```bash
make docker
```

**Important:** `make docker` already performs both operations internally:

1. Builds the Docker image using `docker build`.
2. Starts a container using `docker run`.

Therefore, you do **not** need to execute `docker build` or `docker run` manually when using `make docker`.

The other Make commands (`make test`, `make run`, `make demo`, `make heldout`, `make eval`, and `make bench`) execute using your local Python environment. They do not require Docker.

Docker is an alternative execution environment for verifying containerized execution and reproducibility.

If you want to run a specific command inside an already-built Docker image instead of using the Make targets, you can use Docker directly:

```bash
docker run --rm yubi-voice-audit python -m voiceaudit demo -n 5
docker run --rm yubi-voice-audit python -m pytest -q
```

These are optional alternatives, not prerequisites.

### Evaluation datasets

- **Dataset A:** Synthetic calls using development wording.
- **Dataset B:** Synthetic calls using paraphrased wording.
- **Independent evaluation dataset:** 459 independently worded English evaluation calls, including 210 calls with violations.

`make run` already includes all three datasets. `make heldout` runs the Independent evaluation separately. The Independent evaluation currently reports detection accuracy metrics, not throughput or latency.

### Custom input

To audit your own JSONL file:

```bash
python -m voiceaudit audit --input data/sample_calls.jsonl
```

## Architecture

```text
Calls (JSONL / stream)
   |
   v
SHARDER
CRC32(customer_id) % N
   |
   v
N WORKERS (ProcessPool, shared-nothing)
   |
   v
CallSession
9 streaming monitors + FrequencyGuard
   |
   v
FAIL-CLOSED HANDLING
Monitor exception -> AUDITOR_ERROR violation
   |
   v
SQLITE SINK
PRIMARY KEY(violation_id) + INSERT OR IGNORE
   |
   v
TIER-2 STATISTICS
Per-agent-version rates, one-sided z-test,
Bonferroni correction
   |
   v
REPORT
Throughput, latency percentiles,
precision, recall and Wilson confidence intervals
```

Layout: `src/voiceaudit/{models,textutil,engine,pipeline,sink,stats,synth,report,cli}.py`, `rules/{pii,identity,disclosure,obligations,conduct,schedule}.py`.

### Why this design

| Decision | Reason |
|---|---|
| Deterministic rules | Fast, reproducible and explainable auditing. |
| Streaming state machines | Detects ordering violations and response deadlines as turns arrive. |
| Customer-keyed sharding | Keeps per-customer state within a worker without cross-worker coordination. |
| Deterministic violation identifiers | Supports deduplication of retries and replays. |
| Fail-closed handling | Monitor failures produce reviewable violations instead of silently passing calls. |
| Redaction before persistence | Prevents the audit database from unnecessarily retaining sensitive information. |
| Fault-injection evaluation | Measures precision and recall against known violations and hard negatives. |

### Invariants enforced

The system implements 18 rule IDs covering:

- Spoken PII, including card numbers, Aadhaar and PAN.
- OTP, CVV and PIN solicitation.
- Disclosure before identity verification.
- Third-party information disclosure.
- AI identity and recording disclosures.
- False claims of being human.
- Opt-out handling.
- Distress and self-harm escalation.
- Threats, harassment and abusive language.
- Unauthorised waivers and guaranteed-return promises.
- System-prompt leakage.
- Repetition loops.
- Customer-local calling hours.
- More than three calls per customer per day.

### Input format

JSONL, with one call per line:

```json
{
  "call_id": "call-001",
  "customer_id": "customer-001",
  "agent_id": "agent-001",
  "agent_version": "v1.0",
  "start_utc": "2026-01-01T10:00:00Z",
  "tz_offset_min": 330,
  "turns": []
}
```

Each turn contains speaker, kind, text, tool and result fields. See `data/sample_calls.jsonl` for an example.

### Extending the system

Subclass `Monitor` or `ObligationMonitor`, implement `on_start`, `on_turn` and `on_end`, and register the monitor in `DEFAULT_MONITORS`.

## Honest limitations

Tier 1 uses lexical rules. Violations expressed without matching vocabulary may be missed. English transcripts only are supported; Hindi, Hinglish and other languages are not currently supported.

Synthetic accuracy of 1.000 on datasets A and B is an upper bound because the generator and detector share an author. On the Independent evaluation set, precision is 0.875 and recall is approximately 0.61.

The streaming demo simulates incremental auditing. It is not connected to a real telephone or production voice-agent system.

Potential future improvements include an asynchronous LLM judge for ambiguous cases, a human review queue and independently labelled production samples.