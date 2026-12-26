# Phase 1 implementation report — 2026-12-24

**Acceptance status: passed on 2026-12-24 for the local Phase 1 gate.** Docker services were healthy, migrations and Kafka topic creation succeeded, all 19 automated tests passed including real integration tests, and two 1-million-record runs reproduced the same hashes. This validates the stated synthetic/local acceptance criteria; it is not manufacturing validation or a production deployment. No later phase has been started.

## 1. Implemented

- Local Compose services with pinned PostgreSQL, ClickHouse, and Kafka images, named persistent volumes, health checks, localhost ports, and environment-supplied credentials.
- Rerunnable PostgreSQL and ClickHouse SQL migrations and a 24-partition Kafka topic creation command.
- PostgreSQL factory, instrument, operator, batch/product, metric, reference, calibration, anomaly-report, investigation, task, and append-only audit schemas with constraints and indexes.
- ClickHouse append-only measurement attempt table and global canonical/conflict views. No data is loaded in this phase.
- Versioned raw measurement JSON Schema and a deterministic simulator with control and fault configs, matched peer readings, and a balanced Gauge R&R block.
- Operational/truth output separation, hashes in manifests, a streaming dataset verifier, automated local and Docker integration tests, and a GitHub Actions workflow.

## 2. Decisions and alternatives

See [Phase 1 decisions](PHASE1_DECISIONS.md). The central choices are single-node KRaft for local development, append-only attempts and exact conflict detection instead of merge-dependent deduplication, standard-library streaming NDJSON instead of a heavier generator dependency, and separate truth output instead of labels in events. The integration test showed canonical counts and conflict flags unchanged across repeated reads and a forced ClickHouse `OPTIMIZE ... FINAL` for its fixtures. A global canonical query has a known potential cost. Versioned SQL is rerunnable, but the first migration does not yet verify a schema checksum.

## 3. Files created or modified

- Infrastructure: `compose.yaml`, `.env.example`, `.gitignore`, `infra/postgres/migrations/001_core.sql`, `infra/clickhouse/migrations/001_measurements.sql`, `scripts/migrate.ps1`, `scripts/migrate.sh`.
- Simulator/contracts: `services/__init__.py`, `services/simulator/{__init__,__main__,simulator}.py`, `configs/{demo,fault_demo,large}.json`, `contracts/raw_measurement.v1.schema.json`, `pyproject.toml`.
- Verification/docs: `tests/{__init__,test_simulator,test_contract,test_migrations_integration,test_gitignore}.py`, `scripts/verify_dataset.py`, `.github/workflows/phase1.yml`, `README.md`, `docs/PHASE1_DECISIONS.md`, this report; updated `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/CONTRACTS.md`, and `docs/IMPLEMENTATION.md`.

## 4. Tests executed and results

| Check | Actual result |
| --- | --- |
| Docker and Compose | Docker Engine/CLI `29.6.2`; Compose `v5.3.1`. Used the Docker executable at the user-provided Docker Desktop path. `docker compose config --quiet` passed. |
| Infrastructure health | PostgreSQL `17.6`, ClickHouse `25.8.11.66`, and Kafka `4.1.2` started and were healthy. They were stopped for isolated integration tests, restored, and healthy again. |
| Migrations and topic | `scripts/migrate.ps1` completed. PostgreSQL `schema_migrations` has version 1; ClickHouse lists `measurement_attempts`, `canonical_measurements_v1`, and `measurement_conflicts_v1`; Kafka describes `measurements.raw.v1` with 24 partitions and replication factor 1. |
| Full test suite | `OPTITRACE_INTEGRATION=1 uv run --extra test pytest -q -p no:cacheprovider`: **19 passed**, zero skipped, in 22.12 seconds on the final run. Tests include rerunnable migrations, PostgreSQL foreign key rejection, topic partitions, duplicate/conflict behavior, cross-factory conflict exclusion, repeated queries before/after `OPTIMIZE ... FINAL`, all three metric JSON Schemas with negative unit/UUID cases, and Git ignore semantics. |
| Dataset verification | `scripts/verify_dataset.py` streamed every event, verifying count, hashes, UUIDv5 identity, monotonic per-instrument sequence, metric units/ranges, timestamps, metadata references, label references, and truth separation. Both full runs passed. |
| Reproducibility | Two independent 1,000,000-record runs with the same config and seed produced the same event SHA-256 `0db1a155b4834057c2c96852b3889ffcfabc4034b967f452a47fb0b026221fca` and identical metadata hashes. The second copy was removed after comparison. |
| Git ignore | A temporary Git repository using this project's `.gitignore` reported `.env`, operational datasets, and restricted truth datasets ignored; `.env.example` was not ignored. An automated regression test passed. The project root itself has no `.git` directory. |

The earlier local-only test run skipped Docker and JSON Schema checks. Test dependencies were then installed in a workspace-local uv environment (`pytest 9.2.0`, `jsonschema 4.26.0`), and the full suite passed. Docker was initially outside the sandbox path; the user supplied its location and access was granted for the acceptance run. An initial local credential-generation command used an unavailable PowerShell API; it was corrected and the `.env` file was regenerated before startup. One manual ClickHouse query was shortened by Windows shell quoting, then rerun through stdin successfully. No application correctness failure remained after the final suite.

### Full-scale generation measurements

| Item | Measured value |
| --- | ---: |
| Config | `configs/large.json`, seed `20260101`, 3 factories, 80 instruments, 200 batches, 90 days, 1,000,000 events, no injected faults |
| Config SHA-256 | `4e4a8516df4c1fd7b8f0e04b8a486417ab4694e257ea97efe43bcba4f886f756e` |
| First run elapsed / sampled peak working set | 32.816 s / 40,599,552 bytes (200 ms samples) |
| Second run elapsed / process-reported peak working set | 37.116 s / 40,550,400 bytes |
| `measurements.ndjson` | 645,108,801 bytes |
| Operational directory total | 647,961,578 bytes |
| Restricted truth directory total | 352 bytes; zero fault labels in this control scenario |
| Generator environment | Windows NT `10.0.26300.0`; Python `3.14.6`; Intel Core Ultra 9 285; physical RAM 34,043,850,752 bytes |

These are two local generation runs, not throughput or accuracy claims for ingestion, analysis, or real manufacturing. Disk size and process memory reflect this control config and host. The retained files are under `data/operational/large_acceptance` and `data/restricted_truth/large_acceptance`, both ignored by Git.

## 5. Remaining limitations

- Single-node Kafka has no replicated durability; plaintext listeners and localhost-bound ports are development settings.
- The global ClickHouse canonical/conflict views passed small integration fixtures but still require query-plan and scale evaluation. The normalized hash serialization will be specified with Spark in Phase 2.
- The simulator is a simplified additive model, not real optical process validation. It does not publish to Kafka, ingest into a database, compute statistics, or expose an agent/frontend.
- Truth labels are separated and excluded from operational artifacts; an investigation agent does not exist yet, so its future deployment mount boundary remains to be tested in that phase.
- No raw-data archive, backup/restore, or 1-million-record infrastructure benchmark is claimed. The full-scale measurement here is simulator generation only.
- The workspace has no Git repository; ignore-pattern behavior was checked in a temporary repository. The Phase 1 GitHub Actions workflow was added but not observed running in a hosted CI environment.

## 6. Exact reproduction commands

From the repository root in PowerShell, with Docker Desktop/WSL2, Python, and uv available. Add the Docker Desktop CLI directory to `PATH` if needed:

```powershell
Copy-Item .env.example .env
# Replace password placeholders in .env.
$env:PATH = "$(Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin');$env:PATH"
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
docker compose up -d --wait
./scripts/migrate.ps1
docker compose stop
$env:OPTITRACE_INTEGRATION = '1'
uv run --extra test pytest -q -p no:cacheprovider
Remove-Item Env:OPTITRACE_INTEGRATION
docker compose up -d --wait
python -m services.simulator --config configs/large.json --operational-dir data/operational/large_repro --truth-dir data/restricted_truth/large_repro
python -m scripts.verify_dataset --operational-dir data/operational/large_repro --truth-dir data/restricted_truth/large_repro
```

Use new output paths on each simulator run. The integration suite starts a second Compose project with the same host ports, so stop the main stack before that suite and restore it afterward, or run the suite when the main stack is down. The acceptance run did that stop/restore explicitly. For WSL2/Linux, use `cp .env.example .env` and `bash scripts/migrate.sh`; the other Python commands are the same. Do not commit `.env` or generated `data/` files.

## 7. Interview concepts

- Why at-least-once transport requires stable identities and read-time deduplication; why a ClickHouse merge alone cannot prove uniqueness.
- How to distinguish an instrument shift from a product shift using repeated parts and independent instruments.
- Why a fully crossed parts × instruments × operators × repeats design matters for Gauge R&R.
- How a deterministic seed, frozen configuration, hashes, and inaccessible truth labels support reproducible evaluation without label leakage.
- What single-node Kafka and two databases guarantee in this local test, and which recovery or production claims remain untested.

The Phase 1 local acceptance gate passed. Stop at Phase 1; the next phase still requires project-owner approval.
