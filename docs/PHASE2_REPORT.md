# Phase 2 implementation and acceptance report — 2026-12-24

**Status: passed for the tested local synthetic ingestion scenarios.** The Phase 1 gate had passed before Phase 2 began. This report does not claim production deployment, real manufacturing validation, general zero loss, host fault tolerance, or measured million-record ingestion throughput. Phase 3 has not begun.

## 1. Implemented

- Two explicit CSV/JSON Lines vendor adapters with stable UUIDv5 IDs, source provenance, documented unit conversion and a durable SQLite outbox and local quarantine.
- Batched Kafka publication with `acks=all`, producer idempotence, local ack tracking, bounded exponential retry, restart replay, and structured logs.
- Pinned Spark 3.5.10 container and Kafka connector, durable checkpoint volume, v1 validation/normalization, UTC event and ingest times, late flag, invalid quarantine, ClickHouse attempt writes, and normalized/invalid derived Kafka events.
- Four JSON Schemas and Kafka topics (alert contract/topic reserved, no alert producer), ClickHouse ingestion migration and exact invalid-attempt view.
- Real local fault test that crashes collector and Spark at transaction boundaries, interrupts ClickHouse, replays events, validates derived JSON Schemas, and reconciles warehouse IDs.

## 2. Decisions and alternatives

See [INGESTION.md](INGESTION.md). The warehouse keeps every attempt in MergeTree and canonical/conflict views perform exact global grouping. This avoids relying on ReplacingMergeTree's asynchronous merges, at the cost of potentially expensive reads. Kafka and ClickHouse cannot share a transaction, so derived topics are at least once and the ClickHouse canonical view is the authoritative analytical input. Spark materializes at most 1,000 events per microbatch on the driver for the current local target; scaling this path requires a separate benchmark and a proven replay-safe parallel sink. The edge keeps acked rows, so outbox retention and capacity management remain explicit gaps. The Aster `session_id` must be durable and nonrepeating; reusing session plus sequence with a different reading creates a conflict, as intended.

The initial real Spark run failed because ClickHouse JSONEachRow did not accept the RFC 3339 `T...Z` timestamp in the inserted DateTime64 field. The sink now converts only the ClickHouse wire timestamp to its accepted UTC format; source bytes and event timestamps remain intact. A regression test covers it. The first fault-test iterations also exposed an integration harness Kafka-client lifetime issue, Windows IPv6 resolution, and cross-run ID reuse. The harness now holds the admin client, pins host Kafka connections to IPv4, and uses a unique test boot session. These were fixed before the final passing run.

## 3. Files created or modified

- Edge: `services/edge/{__init__,__main__,collector,vendors}.py`, `services/edge/migrations/001_outbox.sql`.
- Stream: `services/stream/{__init__,job,normalize,sink}.py`, `infra/stream/{Dockerfile,run.sh}`.
- Schemas/migrations: `contracts/{raw_measurement,normalized_measurement,invalid_measurement,alert}.v1.schema.json`, `infra/clickhouse/migrations/002_ingestion.sql`, `scripts/migrate_ingestion.{ps1,sh}`, `compose.yaml`, `pyproject.toml`, `uv.lock`.
- Tests and fixtures: `tests/test_edge.py`, `tests/test_stream_normalize.py`, `tests/test_phase2_integration.py`, `tests/fixtures/{aster.csv,prism.jsonl}`; `.github/workflows/phase1.yml` installs the ingestion test dependency.
- Documentation: `AGENTS.md`, `README.md`, `docs/{ARCHITECTURE,CONTRACTS,IMPLEMENTATION,INGESTION,PHASE2_REPORT}.md`.

## 4. Tests executed and actual results

| Check | Result |
| --- | --- |
| Final fast suite, `uv run --extra test --extra ingest pytest -q -p no:cacheprovider` | **25 passed, 5 skipped** in 1.09 seconds. Four skipped tests are the Phase 1 isolated Compose integration suite, which was already executed for the Phase 1 gate; the fifth is the opt-in Phase 2 integration test. |
| CI-style unit selection, `pytest -q -m 'not integration'` | **25 passed, 5 deselected** in 1.06 seconds. |
| Phase 2 real integration, `OPTITRACE_PHASE2_INTEGRATION=1` | **1 passed** in 75.55 seconds in the final run. Used live Kafka, Spark, ClickHouse, SQLite, and Docker process/service interruption. |
| Real failure boundaries | Offline broker connection; collector process death before publish; broker ack followed by process death before SQLite ack; Spark death after ClickHouse insert but before checkpoint; Spark restart/replay; stopped ClickHouse; repeated raw event; malformed JSON; 3-day-late valid event; conflicting valid payload. All asserted in the passing test. |
| Final reconciliation, unique test topic | **9** distinct Kafka offsets, **16** physical ClickHouse rows, **7** replayed physical rows, **4** expected and stored unconflicted valid IDs, **1** expected and stored invalid attempt, **1** explicit conflicting measurement, **0** missing expected canonical IDs. The conflict was excluded from canonical analytics. Before conflict injection, **5** canonical IDs were counted once each. |
| Derived Kafka contracts | Consumed six normalized and one invalid event from the unique test topic after Spark restart; JSON Schema validation passed for each. Alert topic was created but has no Phase 2 producer. |
| Recovery timings, final run | Offline failed publish detection **2.02 s**; subsequent Kafka replay acknowledgement **0.53 s**; Spark post-crash replay **7.33 s**; ClickHouse outage Spark failure **10.53 s**; Spark run after ClickHouse returned **7.19 s**; post-conflict Spark run **7.24 s**. These include container/Spark startup for this small fixture and are not throughput or SLA results. |
| Infrastructure | PostgreSQL, Kafka, and ClickHouse healthy after fault testing. Raw, normalized, invalid, and alert topics exist; normalized topic has 24 partitions and replication factor 1. |
| Rerunnable setup | `docker compose config --quiet` and `./scripts/migrate_ingestion.ps1` both exited successfully after the final fault test. Kafka emitted its standard period/underscore metric-name collision warning; no conflicting topic was created. |
| Gitignore | `.env`, `data/`, `.venv/`, `.uv-cache/` and Python caches remain ignored. Fault metrics are stored under `data/phase2/`, not committed. |

The final raw measurement fixture was small (nine Kafka offsets) to isolate failure semantics. Phase 1's 1-million-record simulator result is reported separately; **Phase 2 ingestion of one million records was not run**. The Phase 1 isolated migration integration tests were not rerun during the final Phase 2 command because they require stopping the main stack and were already accepted in Phase 1. All Phase 2 fault tests and the fast suite were executed. The timing and reconciliation artifact for the final run is `data/phase2/integration_result.json` (gitignored).

## 5. Remaining limitations

- Single-node Kafka replication factor 1, local Docker volumes, and one SQLite disk do not protect against host or disk loss. The test does not demonstrate zero loss outside the named process/network/service failures.
- Outbox size is not bounded by a quota, acknowledged rows are not purged, and no raw archive or recovery beyond Kafka retention exists. Disk capacity, integrity check, backup, and longer-outage operation need a later gate.
- Spark uses a 1,000-row driver-side microbatch and a local two-core master. No throughput, memory, backlog, or 1-million-record end-to-end benchmark was performed.
- Derived-topic writes are not atomic with ClickHouse or with each other. A derived consumer must use deterministic event IDs and conflict-aware deduplication. Analytics must use the canonical ClickHouse view; direct physical-row or topic counts can double-count.
- Source files are processed by explicit CLI invocation. There is no file watcher, offset manifest, device acknowledgement protocol, encrypted transport, multiwriter SQLite coordination, automated alerting, or retry orchestration service. The CLI status reports counts but not aged-queue alerts.
- Future clock skew is retained as `invalid`; a reviewed `time_untrusted` workflow is not implemented. External instrument registry checks are deferred.
- The fault injection paths are test-only environment/CLI hooks. Real crash timing and infrastructure behavior vary; results apply only to the tested conditions and environment.

## 6. Exact reproduction commands

PowerShell from `<LOCAL_PROJECT>`, with Docker Desktop running and `.env` populated as in README:

```powershell
$env:PATH = "$(Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin');$env:PATH"
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
uv sync --extra test --extra ingest
docker compose up -d --wait
./scripts/migrate.ps1
./scripts/migrate_ingestion.ps1
docker compose --profile stream build spark
uv run --extra test --extra ingest pytest -q -p no:cacheprovider
$env:OPTITRACE_DOCKER = Join-Path (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin') 'docker.exe'
$env:OPTITRACE_PHASE2_INTEGRATION = '1'
uv run --extra test --extra ingest pytest -q tests/test_phase2_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_PHASE2_INTEGRATION
Get-Content data/phase2/integration_result.json
```

The integration test temporarily stops and restarts the Compose ClickHouse service. It creates a unique Kafka test topic and persistent checkpoint directory on each run. See [INGESTION.md](INGESTION.md) for collector and one-shot/continuous Spark commands.

## 7. Interview concepts

- Why broker acknowledgments and SQLite acknowledgment tracking have a crash window, and why stable source IDs are needed even with an idempotent Kafka producer.
- Why Kafka offsets, source measurement IDs, and ClickHouse physical rows count different things; how the canonical and conflict views prevent silent double-counting and concealed disagreement.
- Why a Structured Streaming checkpoint does not make an external ClickHouse HTTP sink exactly once, and how a replay-safe attempt ledger handles a post-insert crash.
- How event time, collector time, broker time, late arrival, and untrusted clocks affect downstream statistical windows.
- Why multi-sink Kafka/ClickHouse writes need explicit ordering and consumer deduplication, and what a seven-day single-broker retention window does not guarantee.

Phase 2 stops here. Phase 3 requires project-owner approval under `AGENTS.md`.
