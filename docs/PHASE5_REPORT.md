# Phase 5 implementation report — synthetic MVP

**Status:** The owner explicitly accepted Phase 5 for the **synthetic MVP** based on the reported implementation and validation. This is a local synthetic demonstration, not a production or real manufacturing validation. Phase 5B and Phase 6 are not authorized.

## Scope delivered

- FastAPI operational reads for factories, instruments, measurement and reference histories, batch quality, Phase 3 statistical analyses, Gauge R&R, matched station agreement, ingestion and quarantine, investigations, reports, maintenance, calibration, technicians and audit.
- React/TypeScript dashboard with six views: operations, instruments, statistical analytics, investigations, ingestion health, and calibration/maintenance. All displayed operational values come from API responses; missing pipeline counters are marked unavailable.
- PostgreSQL backed investigation queue with a separate worker. Reports reuse the Phase 4 deterministic and hybrid services. Statistical computations reuse Phase 3 modules. The model cannot approve maintenance.
- Idempotent synthetic operational seed derived from the Phase 3 warehouse acceptance cases and their **operational decisions**, not hidden truth labels. Historical Phase 4 results and evaluation artifacts were left intact.

## Local setup and reproduction

From `<LOCAL_PROJECT>`, with Docker Desktop running:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test]'
cd web
npm ci
cd ..
# Populate .env from .env.example with local DB values and a new OPTITRACE_API_TOKEN.
# Set OPTITRACE_API_ACTOR_ID to an authorized operator UUID for maintenance UI actions.
.\scripts\start_dashboard.ps1
# Open http://127.0.0.1:5173 and enter the API token in the local sign-in form.
```

The start script starts PostgreSQL, ClickHouse and Kafka if needed, applies migration 005, seeds operational records, and starts the API, worker and Vite server. It binds Vite, API and Ollama to local loopback. The token is held in browser memory only. The synthetic warehouse must already have Phase 2/3 measurement data for analytics; the seed expects `data/phase3/warehouse_acceptance/cases.json` and `warehouse_decisions.json`.

## API and data boundaries

`/dashboard/factories`, `/dashboard/instruments`, `/dashboard/batches`, `/dashboard/investigations`, `/dashboard/maintenance`, `/dashboard/calibration`, `/dashboard/technicians`, `/dashboard/audit` use bounded `limit`/`offset`. Detail routes under `/dashboard/instruments/{id}` expose measurements, references, statistics, gauge and agreement. `/dashboard/batches/{id}/quality`, `/dashboard/overview`, and `/dashboard/ingestion` accept time and factory filters where relevant. `/dashboard/investigations/{id}/reports` returns stored validated reports and evidence. `POST /investigations/{id}/jobs` takes a typed 31-day-or-less window, method (`deterministic_rule` or `hybrid`), and required `Idempotency-Key`. `GET /investigation-jobs/{id}` exposes status; `POST .../cancel` cancels queued jobs only. Existing Phase 4 routes own maintenance proposals, scheduling, approval and audit.

Bearer authentication, role authorization and factory scopes use the existing API principal. Invalid input yields 422; missing or forbidden resources follow the existing consistent error handlers. PostgreSQL queries use bound parameters with connection statement timeout; ClickHouse uses typed query parameters with execution/result limits. Warehouse outages show an unavailable state for affected views. Data freshness shows the latest actual ingest timestamp.

## Background work and reliability

The API only enqueues work. A separate process claims PostgreSQL rows with `FOR UPDATE SKIP LOCKED`, a 15-minute lease and at most two attempts. A failed attempt is recorded, then becomes eligible after 30 seconds; an expired lease is recorded as worker loss and reclaimed. Report, job success and audit commit in one transaction, and a unique job relation prevents duplicate report runs. A repeated enqueue key returns the prior job. `queued`, `running`, `succeeded`, `failed`, and `cancelled` are observable states. Hybrid provider/validation failure uses Phase 4's explicitly labeled deterministic fallback when possible; a hard failure remains visible, not silently discarded. Restarting the worker resumes queued or expired jobs. The UI polls job status without blocking other requests.

## Frontend behavior and design

The six views use a restrained neutral design with status colors and accessible form labels. Charts label **statistical control limits** separately from **engineering specification limits**, which are unavailable in this dataset. Baselines are taken from recorded operational baseline endpoints when present; otherwise the first 40 readings are a clearly limited fallback. The UI shows measurement units, sample sizes, missing evidence, qualitative uncertainty, provider, model, tool-call count and explicit fallback status. It does not show hidden fault labels or fabricate agent traces. Network requests abort after 12 seconds and expose error states. Empty measurement cohorts and unavailable ingestion metrics are explicit. Approval and scheduling remain server-authorized and version checked.

## Validation

The final full Python regression run (`.\.venv\Scripts\python.exe -m pytest -q`) reported **81 passed, 9 skipped** in 7.91 seconds. The skips are opt-in infrastructure tests; one deprecation warning comes from the installed FastAPI/Starlette `TestClient` integration. With `OPTITRACE_PHASE3_INTEGRATION=1`, `OPTITRACE_WORKFLOW_INTEGRATION=1`, and `OPTITRACE_PHASE5_INTEGRATION=1`, the selected live checks and API tests reported **11 passed** in 12.33 seconds. The destructive Phase 2 container restart and Kafka/Spark reference ingestion opt-in tests were not rerun against the active demo stack; their non-destructive regressions passed in the full suite.

In `web/`, `npm run typecheck`, `npm run lint`, `npm run test` (**1 component test passed**), and `npm run build` all passed. `npm run e2e` reported **1 passed** in 6.6 seconds using headless Edge against the local API and seeded databases. It checked anomaly identification, statistical evidence, investigation creation and report review, cited evidence, an authorized approval, a 401 for unauthorized approval, and a 409 on a repeated action. The browser workflow used deterministic investigation; no new LLM performance claim is made. Six actual screenshots are saved under `data/phase5/screenshots` and copied to the Phase 5 review deliverables.

### Nine default-suite infrastructure skips

The full-suite `-rs` run confirmed the exact skips below. A skip means the default command did not run that test; it is not a passing result. Three checks were run separately with their opt-in flags as part of the **11 passed** live checks above.

| Test | Default skip reason | When to execute |
| --- | --- | --- |
| `test_analysis_integration.py::test_canonical_warehouse_read_ignores_duplicate_and_conflict` | `OPTITRACE_PHASE3_INTEGRATION` unset | Run with local ClickHouse after warehouse or canonical-view changes; **run in Phase 5 validation**. |
| `test_dashboard_integration.py::test_live_dashboard_and_investigation` | `OPTITRACE_PHASE5_INTEGRATION` unset | Run with seeded PostgreSQL and ClickHouse after API, job or dashboard changes; **run in Phase 5 validation**. |
| `test_workflow_integration.py::test_workflow_is_scoped_versioned_idempotent_and_audited` | `OPTITRACE_WORKFLOW_INTEGRATION` unset | Run with local PostgreSQL after authorization, maintenance or audit changes; **run in Phase 5 validation**. |
| `test_migrations_integration.py` (4 tests: rerunnable migrations and constraints, canonical deduplication, global conflicts, Kafka partitions) | `OPTITRACE_INTEGRATION` unset | Run before release after schema or Compose changes on an **isolated Compose project** with free host ports; it creates and removes test volumes. Stop the main stack first or use isolated port mappings. |
| `test_phase2_integration.py::test_real_fault_recovery_and_reconciliation` | `OPTITRACE_PHASE2_INTEGRATION` unset | Run after collector, Kafka, Spark or ClickHouse recovery changes during a maintenance window or on an isolated stack. It deliberately exercises failure/restart behavior. |
| `test_reference_integration.py::test_reference_event_ingests_and_invalid_context_is_quarantined` | `OPTITRACE_REFERENCE_INTEGRATION` unset | Run after reference event contract, adapter, Spark or quarantine changes with local Kafka/Spark/ClickHouse available. |

For the three live checks run during Phase 5, set the three corresponding flags to `1` and run `.\.venv\Scripts\python.exe -m pytest -q tests\test_analysis_integration.py tests\test_workflow_integration.py tests\test_dashboard_integration.py tests\test_dashboard_api.py`. Run the other six only in the stated infrastructure conditions. Their historical results, if any, remain in prior phase reports; Phase 5 does not claim to have rerun them.

## Acceptance preservation

The accepted source is preserved as a source-only snapshot with a SHA-256 manifest in the Phase 5 review deliverables. The archive excludes `.env`, virtual environments, `node_modules`, generated datasets, and hidden fault truth. The six screenshots are preserved both in `data/phase5/screenshots` and as review deliverables; their hashes are in the manifest. Existing Phase 3 and Phase 4 evaluation files are unchanged and individually hashed in that manifest. This acceptance update changes documentation only; statistical and AI behavior remains as tested.

## Security and remaining limits

The bearer token in `.env` is a **single-user local MVP** mechanism. There is no SSO, TLS termination, session management, network isolation audit or production hardening. The authorization model is enforced server-side, but deployment behind a production identity proxy has not been tested. Collector backlog, Kafka consumer lag and Spark failure counters are not instrumented; the dashboard labels them unavailable. Existing warehouse data is synthetic, and some cohorts lack a balanced crossed Gauge R&R design. Some nested analytical responses use flexible dictionaries rather than fully specified Pydantic field models; the published API contract needs further schema hardening before production integration. The fixed Phase 3 statistical methods have their documented distribution and independence assumptions. Instrument approval does not execute physical maintenance. Neither the dashboard nor the local LLM has been validated against actual optical manufacturing data.

## Engineering decisions

- Kept PostgreSQL as the durable job store instead of adding Redis/Celery. The existing transactional DB supports the required queue, lease and idempotency semantics.
- Kept ClickHouse as the measurement read source and Phase 3 modules as the sole numerical implementation.
- Kept deterministic root-cause attribution authoritative. Phase 4's unfavorable model results remain valid and are not overwritten by a UI demo.
- Preserved the historical Phase 4 evaluation artifacts. A factory UUID-to-code lookup and UTC serialization correction make operational dashboard evidence retrieval compatible with the warehouse's identifiers; these are implementation compatibility changes, not a new model evaluation.

For interviews: explain at-least-once ingestion versus idempotent side effects, separation of control and specification limits, durable worker leases and restart recovery, evidence provenance, and why a synthetic dashboard demo does not establish real-world metrology accuracy.
