# OpticLens

[![GitHub Actions](https://github.com/Zayd-AG/OpticLens/actions/workflows/phase1.yml/badge.svg?branch=main)](https://github.com/Zayd-AG/OpticLens/actions/workflows/phase1.yml)

OpticLens is an independent, local-first platform for exploring optical manufacturing measurement quality with **synthetic data**. It connects durable ingestion, deterministic statistical evidence, bounded investigation, calibration records and a browser dashboard. It has not been validated on real factory data or deployed as a production service.

Manufacturing engineers need to tell product variation apart from measurement-system faults. A drifting station, a defective batch and an environmental change can produce similar trends. OpticLens preserves source readings and provenance, screens for anomalies, and presents evidence for a human maintenance decision.

## Architecture

```mermaid
flowchart LR
  V[Vendor CSV and JSON sources] --> E[Edge adapters and SQLite outbox]
  E --> K[Kafka raw events]
  K --> S[Spark validation and normalization]
  S --> C[(ClickHouse attempt ledger)]
  S --> Q[Quarantine evidence]
  C --> A[Canonical views and deterministic statistics]
  P[(PostgreSQL instruments, calibration, jobs, audit)] --> API[FastAPI]
  A --> API
  API --> W[Durable investigation worker]
  W --> D[Deterministic attribution]
  W --> L[Optional local Ollama annotation]
  D --> P
  L --> P
  API --> UI[React and TypeScript dashboard]
  UI --> H[Human maintenance approval]
  H --> P
```

The edge collector retains original vendor fields and buffers accepted events in SQLite. Kafka delivery and Spark processing are **at least once**. ClickHouse stores every delivery attempt. A physical reading has a stable ID from instrument, boot/session and sample sequence; a versioned material-content tuple distinguishes a genuine changed reading from a new collector timestamp or duplicate delivery. Canonical views admit one material content and one valid decision per ID; conflicts and invalid attempts stay visible. PostgreSQL holds operational records, durable investigation leases, approvals and audit history. Synthetic ground truth stays in separate evaluation files and is unavailable to the investigation worker. See [architecture](docs/ARCHITECTURE.md), [contracts](docs/CONTRACTS.md), [ingestion](docs/INGESTION.md) and [material identity](docs/PHASE7B2_IDENTITY_DESIGN.md).

## Dashboard

| View | Purpose |
| --- | --- |
| Operations overview | Factory and instrument health, anomaly candidates, freshness and active work |
| Instruments | Inventory, trends, references, calibration and investigations |
| Statistical analytics | Individuals control limits, EWMA/CUSUM evidence, Gauge R&R, agreement, environmental effects and bounded Cp/Cpk |
| Investigations | Durable job state, cited evidence, alternatives and missing information |
| Ingestion health | Attempts, canonical counts, duplicates, conflicts, quarantine and measured freshness |
| Calibration and maintenance | Deadlines, alerts, recommendations, assignments and human approval/audit |

Actual screenshots from the isolated Phase 8 synthetic release demo. The single-instrument agreement view correctly reports insufficient peer evidence:

| Overview | Instruments | Statistics |
| --- | --- | --- |
| ![Operations overview](docs/screenshots/phase8/01-overview.png) | ![Instrument inventory](docs/screenshots/phase8/02-instruments.png) | ![Statistical analytics](docs/screenshots/phase8/03-analytics.png) |
| Investigations | Ingestion | Maintenance |
| ![Investigation view](docs/screenshots/phase8/04-investigations.png) | ![Ingestion health](docs/screenshots/phase8/05-ingestion.png) | ![Calibration and maintenance](docs/screenshots/phase8/06-maintenance.png) |

The anomaly scanner uses an Individuals chart to create **inconclusive review candidates**, not root-cause findings. It runs on the worker's roughly five-minute schedule, considers recently ingested cohorts, supports 48–1,000 canonical readings per cohort, and aborts the whole scan above 500 candidate cohorts. The dashboard shows the latest scan outcome. A missing report does not establish that a station is healthy or even screened. The older broad demo seed exceeds that cap; use the [small release demonstration](docs/RELEASE_DEMO.md) to show automatic screening.

Numerical analysis is deterministic. The accepted Phase 3 `investigate_v2` statistical experiment is **not** the current investigation worker. The operational worker uses validated `ToolGateway` evidence and deterministic root-cause rules; local Ollama may add bounded, evidence-grounded explanation. Invalid annotations produce an explicit deterministic fallback. The model cannot override the deterministic cause or approve maintenance. Hosted adapters are optional; no paid credential is required for the core demo. See [Phase 4](docs/PHASE4_REPORT.md), [operational evaluation](docs/PHASE7_REMEDIATION.md) and [final verification](docs/PHASE7C_VERIFICATION.md).

## Verified synthetic results

These figures describe different workloads and code states. They are not production service-level claims.

| Result | Conditions and evidence |
| --- | --- |
| **1,000,000/1,000,000** canonical readings; no duplicate canonical IDs | Phase 6 staged SQLite → Kafka → Spark → ClickHouse run, with synthetic historical timestamps. Stages ran sequentially; total duration 2,649.04 s. [Result](data/phase6/scale_1m_summary.json) |
| Mixed-route p95 fell **88.6%**, from 11,351.662 to 1,298.607 ms | Concurrency 16, 60 requests per run, same isolated Phase 7B direct-load warehouse before/after API correction. The after run used a fresh API process, not a cold ClickHouse restart; workload differs from Phase 6. [Before](data/phase7b/api_1m_corrected.json), [after](data/phase7b/api_1m_cold16.json) |
| **60/60** functionally valid API responses | Corrected million-ID direct-load fixture, concurrency 16; HTTP status and content checked. One local run. [Result](data/phase7b2/api_1m_cold16.json) |
| **45/45** independent identity cases | Real normalizer, warehouse writer and material-identity migration in isolation. [Verification](docs/PHASE7C_VERIFICATION.md#4-measurement-identity) |
| **40/40** jobs saved one result each across four workers | Isolated fault test with a worker and PostgreSQL killed; an abandoned lease was expired by the test. Computation can repeat. [Verification](docs/PHASE7C_VERIFICATION.md#6-worker-recovery) |
| **16** concurrent maintenance proposals produced **one** task | Isolated PostgreSQL/API test. [Verification](docs/PHASE7C_VERIFICATION.md#6-worker-recovery) |
| **172 passed**, **19 skipped** in the Python suite; **5** frontend tests passed | Phase 8 local validation after the approved matched-part correction. [Release report](docs/PHASE8_REPORT.md) |
| **172 passed**, **4 skipped**, **15 deselected** in hosted Python checks; **4** Compose migration checks and **5** frontend tests passed | Both jobs passed in [GitHub Actions run 52005666025](https://github.com/Zayd-AG/OpticLens/actions/runs/52005666025). Hosted checks use their own test selection and environment. |
| **170 passed**, **19 skipped** in the main Python suite; **12** opt-in cases passed separately | Historical Phase 7C local validation; seven demo-dependent cases were not rerun at that phase. [Verification](docs/PHASE7C_VERIFICATION.md#final-validation) |
| **46/50 (92%)** observable persistent-drift recall | **Experimental Phase 3** synthetic subset fixed before evaluation. Overall drift recall **70/243 (28.81%)**. This does not describe the operational worker. [Acceptance](docs/PHASE3_ACCEPTANCE.md#3-final-performance-and-coverage) |
| **2.554×** Spark-stage speedup | Separate 100K benchmark-only test increased the offset cap from 1,000 to 10,000: 133.163 s to 52.141 s. The larger cap was **not deployed**. [Result](data/phase6/spark_offsets_10000_100k_v2.json) |

The operational worker completed **162/162** held-out synthetic investigations. Exact-label accuracy was **67/162 (41.36%)**, including 18 correct abstentions. It classified 64 cases: **49/64 (76.56%)** were correct when classified, so classification coverage was **39.51%** and abstention **60.49%**. Overall instrument-drift recall was **6/18 (33.33%)**. These operational cases differ from the Phase 3 experiment. [Full matrix](data/phase7b/operational_workflow_summary.json).

Automatic screening flagged **69/126** known-fault, **2/18** clean and **15/18** ambiguous synthetic cases. The two clean alerts are review candidates, not attributed false faults. Forecasting remains experimental and read-only: it missed **14/27** eligible future tolerance crossings and abstained on **56/120** cases. The change-point experiment alerted on **18/60** clean cases and was rejected for operational use. Neither standalone LLM nor hybrid evaluation established independent root-cause accuracy improvement. See [Phase 5B](docs/PHASE5B_REPORT.md), [scanner artifact](data/phase7b/anomaly_scan_score.json) and [Phase 4](docs/PHASE4_REPORT.md).

## Run locally

Prerequisites: Python 3.13, Node.js 22, Docker Desktop with WSL2 on Windows or Docker Compose v2 on Linux, and enough disk/RAM for PostgreSQL, ClickHouse, Kafka and optional Spark. The Phase 6 1M run used a 34 GB RAM host and reached only 1.835 GiB sampled free memory; the small demo is the practical starting point. Local Ollama with Qwen3 14B is optional and needs substantially more memory/VRAM. No paid API credential is needed.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test,ingest,api]'
Copy-Item .env.example .env
# Edit .env: set distinct local database passwords and API token; keep it private.
docker compose up -d --wait postgres clickhouse kafka
.\scripts\migrate.ps1
cd web
npm ci
cd ..
```

Use the [clean installation guide](docs/CLEAN_INSTALL.md) for isolated ports, seeded data, API/frontend/worker startup, Linux commands and troubleshooting. The [release demo guide](docs/RELEASE_DEMO.md) uses a separate small synthetic dataset and does not alter the preserved original demo stack. PostgreSQL, ClickHouse and Kafka use local single-node configurations; Docker data persists in named volumes. Do not use `docker compose down -v` unless intentionally discarding that environment.

## Tests and project status

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd web
npm run typecheck
npm run lint
npm test
npm run build
```

Isolated migration, identity, Kafka/Spark replay and browser commands are in [clean installation](docs/CLEAN_INSTALL.md) and [isolated identity tests](docs/ISOLATED_IDENTITY_TESTS.md). The [Phase 8 release report](docs/PHASE8_REPORT.md) records release preparation and local validation. The public [v1.0.0 tag](https://github.com/Zayd-AG/OpticLens/tree/v1.0.0) marks the MIT-licensed release; both jobs in [GitHub Actions run 52005666025](https://github.com/Zayd-AG/OpticLens/actions/runs/52005666025) passed. Application behavior and statistical methods are frozen.

Known limits include synthetic-only evidence, frequent operational abstention, scanner cohort/timeliness limits, single-node infrastructure, simplified local authentication, a separate experimental forecast, and no demonstrated LLM accuracy gain. Performance runs do not establish sustained production throughput, universal ClickHouse superiority or real manufacturing reliability. [Final verification](docs/PHASE7C_VERIFICATION.md), [engineering log](docs/ENGINEERING_LOG.md) and [publication privacy plan](docs/PUBLICATION_PRIVACY_REVIEW.md) retain full evidence and unfavorable results.

## License

OpticLens project source is released under the [MIT License](LICENSE). Dependencies keep their own licenses. The repository does not redistribute Python wheels, Node packages, model weights or container images; see the [release review](docs/PHASE8_REPORT.md) for dependency and ownership limits.
