# OptiTrace — local-first synthetic manufacturing investigation

OptiTrace is an independent synthetic optical manufacturing engineering project. It is not an official Meta project and has no real factory deployment or validation. Phases 1–5B are accepted for the synthetic MVP: the local data stack and simulator, durable ingestion, deterministic statistics, bounded investigation and calibration management, a FastAPI/React dashboard, and data-quality and capability extensions. Feature development for this synthetic MVP is complete. Forecasting is experimental and read-only; the unsuccessful change-point experiment is excluded from operational decisions.

Phase 6 synthetic benchmarking and the Phase 7A independent audit are owner-accepted. Phases 7B, 7B.2 and 7C (remediation and independent verification) are also owner-accepted, for a synthetic local-first portfolio project and not for production deployment. Application development is frozen; publication has not been authorized. Accepted limitations and final test results are in [the Phase 7C report](docs/PHASE7C_VERIFICATION.md). The authoritative operational attribution path is the deterministic investigation worker. Historical Phase 3/4 evaluation figures describe other code states and must not be applied to the current worker; see `docs/PHASE7_REMEDIATION.md`. Do not publish the existing Git history before reviewing `docs/PUBLICATION_PRIVACY_REVIEW.md`.

## Requirements

- Windows with WSL2 and Docker Desktop, or Linux with Docker Compose v2.
- Python 3.11 or newer. The simulator itself uses the standard library.
- Free disk space for Docker volumes and generated NDJSON. Size the 1 million run before starting it; the demo is intended for quick checks.

The images are pinned to PostgreSQL `17.6`, ClickHouse `25.8.11.66`, and Apache Kafka `4.1.2`. Kafka runs as one KRaft broker/controller with plaintext listeners bound to localhost for local development. Its replication factor is 1. These settings are not a host-failure-tolerant or secure production deployment.

## Start the local stack

PowerShell from the repository root:

```powershell
Copy-Item .env.example .env
# Edit .env and replace both password placeholders before starting.
docker compose up -d --wait
./scripts/migrate.ps1
docker compose ps
```

WSL2/Linux shell from the repository root:

```bash
cp .env.example .env
# Edit .env and replace both password placeholders before starting.
docker compose up -d --wait
bash scripts/migrate.sh
docker compose ps
```

The migration commands apply all ordered PostgreSQL and ClickHouse migrations and create `measurements.raw.v1` with 24 Kafka partitions. They are rerunnable on a compatible database. Migration 009 rejects preexisting duplicate open maintenance tasks; review those tasks with an authorized operator before retrying rather than silently deleting them. PostgreSQL is reachable on `127.0.0.1:5432`, ClickHouse HTTP/native on `127.0.0.1:8123`/`9000`, and Kafka on `127.0.0.1:19092`; containers use `kafka:9092` for broker access. Named volumes preserve data across `docker compose down`. `docker compose down -v` deletes those volumes and all their data, so use it only when a reset is intended. Keep the Kafka cluster ID in `.env` stable while its volume exists.

Check PostgreSQL with `docker compose exec postgres pg_isready -U optitrace -d optitrace`, ClickHouse with `docker compose exec clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT count() FROM optitrace.measurement_attempts"'`, and Kafka with `docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe --topic measurements.raw.v1`. Change the PostgreSQL user/database if `.env` differs. Health checks are also visible in `docker compose ps`.

## Generate synthetic data

Quick control dataset:

```powershell
python -m services.simulator --config configs/demo.json --operational-dir data/operational/demo --truth-dir data/restricted_truth/demo
```

Fault combination example:

```powershell
python -m services.simulator --config configs/fault_demo.json --operational-dir data/operational/fault_demo --truth-dir data/restricted_truth/fault_demo
```

Default-scale dataset:

```powershell
python -m services.simulator --config configs/large.json --operational-dir data/operational/large --truth-dir data/restricted_truth/large
```

The generator refuses existing output directories to avoid accidental overwrite. Generated operational and restricted-truth directories under `data/` are ignored by Git; small evaluation and benchmark summaries are tracked. Operational output contains `measurements.ndjson`, `metadata.json`, and `manifest.json`. Restricted truth output contains `faults.json`, sparse `event_labels.ndjson`, and its own manifest. **Never mount `data/restricted_truth` into an API or agent container.** A missing operational manifest means generation did not finish; discard that partial directory before rerunning. Data is generated to files only in this phase; it is not sent to Kafka or loaded into either database.

Verify a completed run by streaming through its event identities, references, checksums, ranges, and separate truth labels:

```powershell
python -m scripts.verify_dataset --operational-dir data/operational/demo --truth-dir data/restricted_truth/demo
```

`configs/large.json` requests 3 factories, 80 instruments, 200 batches, 90 days, and exactly 1 million measurement events. `configs/demo.json` requests 1,500 events. Configs can be copied and edited; fault targets use zero-based indices such as `instrument:0`, `batch:0`, `factory:1`, and `operator:1`. Keep development and held-out seeds/configurations separate. Do not tune a method on held-out labels.

## Synthetic model and ranges

For each metric and product, the simulator uses:

```text
observed = true product quality + instrument bias + time-dependent drift
         + temperature effect + operator effect + Gaussian measurement noise
```

Batch/product, instrument, and operator offsets are stable across repeated readings for a seed. A defective batch shifts its products' quality for the full history; a time-limited batch defect is rejected. Temperature follows a simple weekly sine wave around 22 °C. Fault definitions can add a gradual instrument drift, sudden bias, larger noise standard deviation, batch quality shift, factory temperature shift, or operator bias. For gradual drift, `end_fraction` is when the ramp reaches its full magnitude; that bias persists afterward. Multiple faults add together. Values are rounded to four decimal places in the emitted event; a configuration that pushes a value outside a valid range fails rather than clipping it. The model is simplified synthetic data, **not** a validated physical model of optical manufacturing. It omits many real effects, including nonlinear response, wear interactions, actual metrology uncertainty budgets, and factory scheduling.

| Metric | Unit | Valid emitted range | Nominal center | Baseline noise SD |
| --- | --- | ---: | ---: | ---: |
| Optical transmission | percent | 0–100 | 94 | 0.10 |
| Alignment error | mrad | 0–5 | 0.40 | 0.015 |
| Resolution | lp/mm | 0–200 | 82 | 0.7 |

The first block of each dataset is a fully crossed Gauge R&R study: 10 parts × 3 instruments × 2 operators × 2 repeats × 3 metrics in the large config (360 events). The demo uses 6 parts (216 events). Remaining events include configured matched-part peer readings on different instruments in the same factory. Those pairs enable later separation of product and measurement-system variation; this phase does not compute Gauge R&R statistics.

## Tests

Fast tests, using the standard library:

```powershell
python -m unittest discover -s tests -p 'test_*.py' -v
```

With test dependencies installed, `pytest -q` runs the same suite. The Docker integration test is opt-in because it creates and removes an isolated Compose project and its volumes:

```powershell
docker compose stop # Release the main stack's host ports for the isolated test project.
$env:OPTITRACE_INTEGRATION = '1'
python -m unittest discover -s tests -p 'test_*.py' -v
Remove-Item Env:OPTITRACE_INTEGRATION
docker compose up -d --wait
```

Identity and scan-outcome tests on throwaway containers are described in [isolated tests](docs/ISOLATED_IDENTITY_TESTS.md).

The Compose test checks rerunnable PostgreSQL/ClickHouse migrations, required tables/views, and PostgreSQL foreign-key enforcement against actual containers. Docker must be installed and running. Tests do not assert streaming or analytics behavior, which has not been implemented.

See [Phase 2 ingestion commands and recovery design](docs/INGESTION.md), [Phase 2 report](docs/PHASE2_REPORT.md), [architecture](docs/ARCHITECTURE.md), [contracts](docs/CONTRACTS.md), [implementation plan](docs/IMPLEMENTATION.md), [evaluation plan](docs/EVALUATION.md), [Phase 1 decisions](docs/PHASE1_DECISIONS.md), and the [Phase 1 acceptance report](docs/PHASE1_REPORT.md).

## Current phase status

Phase 3 deterministic analysis is accepted for the synthetic MVP; see
[Phase 3 acceptance](docs/PHASE3_ACCEPTANCE.md). Phase 4 now includes the
evidence-driven investigation agent, three provider adapters, calibration
alerts, technician scheduling and audited maintenance approval. Phase 4 is
accepted for the synthetic MVP. Deterministic attribution remains the
authority; local Qwen3 14B through Ollama assists with bounded investigation
and explanation. Independent LLM accuracy or recommendation gains have not
been demonstrated. See the actual model
results and acceptance status in the [Phase 4 report](docs/PHASE4_REPORT.md),
the [evaluation freeze](docs/PHASE4_FREEZE.md), the
[local model manifest](docs/PHASE4_LOCAL_FREEZE.md), the
[separate exploratory diagnostic](docs/PHASE4_EXPLORATORY_POLICY.md), and
`.env.example`. Phases 5 and 5B are accepted for the synthetic MVP. the owner accepted the Phase 6 synthetic local-stack benchmarks documented in the [Phase 6 report](docs/PHASE6_REPORT.md), subject to its limitations. The [acceptance record](docs/PHASE6_ACCEPTANCE.md) preserves unresolved findings. The owner has also accepted the Phase 7A independent audit; see the [engineering review](docs/PHASE7_REVIEW.md) for its open findings. Phase 7B is not authorized.
The historical Phase 1 notes above describe the state at that time.

## Phase 5 local dashboard

The owner authorized a FastAPI and React operational dashboard for the synthetic MVP. See [Phase 5 report](docs/PHASE5_REPORT.md) for setup, API, worker recovery, tests and limitations. Set a local `OPTITRACE_API_TOKEN` and an authorized `OPTITRACE_API_ACTOR_ID` in `.env`, then run `./scripts/start_dashboard.ps1` from PowerShell. Open `http://127.0.0.1:5173` and enter the token. The synthetic seed uses the existing Phase 3 warehouse acceptance case decisions and never imports hidden truth labels. The original Phase 4 model evaluation is unchanged.

## Phase 5B acceptance and next validation gate

[Phase 5B report](docs/PHASE5B_REPORT.md) records the accepted Cp/Cpk, station alias, metadata, schema, scheduler and reconciliation work, plus the full forecasting and change-point results. Forecasts can be inspected in the Statistical analytics view as **experimental, read-only** estimates. They do not trigger maintenance; observed drift and maintenance decisions remain governed by the accepted deterministic analysis and human approval path. The forecast missed 14 of 27 future tolerance crossings among eligible synthetic cases and abstained on 56 of 120 cases. The change-point experiment alerted on 18 of 60 clean cases and remains outside the operational API. Do not tune either method against the frozen result.

The Phase 5 accepted source snapshot and manifest, described in the [Phase 5 report](docs/PHASE5_REPORT.md), remain the regression baseline, and earlier evaluation artifacts are preserved. Four older isolated Compose checks in `tests/test_migrations_integration.py` passed during the explicitly authorized supplemental Phase 5B benchmark gate. The [Phase 6 report](docs/PHASE6_REPORT.md) records those results, the subsequent scale and reliability measurements, and the worker outage finding for Phase 7 independent review. The owner accepted Phase 6 within the synthetic local-stack scope. The [Phase 7A audit](docs/PHASE7_REVIEW.md) is accepted; its fixes are not implemented, and Phase 7B still requires explicit authorization.

## Canonical Git checkout

Phase 6B established the local Git checkout in `$env:USERPROFILE\Documents\Codex\OpticLens` as the canonical source for future review and authorized development. The original `<LOCAL_PROJECT>` remains a backup and holds excluded local artifacts; do not develop in both trees. See [canonical workspace guidance](docs/CANONICAL_WORKSPACE.md) and the [Git history report](docs/GIT_HISTORY_REPORT.md). No GitHub remote has been created.
