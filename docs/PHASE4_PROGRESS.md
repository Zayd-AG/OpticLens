# Phase 4 investigation and workflow progress

**Historical initial workflow slice; superseded by [PHASE4_REPORT.md](PHASE4_REPORT.md).** Phase 3 passed its owner-authorized synthetic-MVP
acceptance review before this work began. The project has not started Phase 5.

## Implemented

- Additive PostgreSQL `002_workflow_idempotency.sql` migration. Workflow create
  requests bind an idempotency key to actor, route and canonical body hash for
  24 hours. A transaction-level advisory lock serializes concurrent retries.
- FastAPI local workflow service with bearer-token authorization, explicit
  viewer/investigator/maintainer roles and configured factory scope. The token
  and database DSN come from environment variables; no credentials are
  committed or returned in errors. A configured active operator is required
  to approve a maintenance task.
- Investigation and maintenance state transitions use optimistic versions.
  Every successful create or state change writes one append-only audit record
  in the same PostgreSQL transaction. Rejected edits leave no audit record.
- Human-added hypotheses must cite evidence IDs already in the linked anomaly
  report. The deterministic draft returns a bounded, explicitly unassessed
  starting point, with `insufficient_evidence` for inconclusive reports. It
  cannot change reports, initiate maintenance or claim numerical confidence.
- Routes: `/health/live`, `/health/ready`, `/anomalies/{id}`,
  `/investigations`, `/investigations/{id}`,
  `/investigations/{id}/hypotheses`,
  `/investigations/{id}/deterministic-draft`, and `/maintenance-tasks` plus
  task ID reads/updates. The deterministic draft route is a local extension;
  it does not masquerade as the asynchronous model draft contract.

## Decisions and alternatives

The existing PostgreSQL schema holds reports, investigations, hypotheses,
tasks and audit. An additive table handles retry keys without overloading
domain records. The workflow uses row locks and version checks in one database
transaction. The single development bearer token has one configured role set
and optional factory scope; multiuser identity and external auth remain future
work. No model adapter is configured, so the deterministic path remains
authoritative. Tool access for a future model will require bounded read-only
queries and independent argument validation.

## Verification

- Phase 4 unit/API tests: 4 passed.
- Phase 4 live PostgreSQL/FastAPI integration: 1 passed in an isolated
  temporary database, including exact audit count, invalid evidence,
  role denial, stale version and idempotency conflict.
- Full local suite after Phase 4 changes: 52 passed, 8 skipped by default.
  The skipped tests require explicit Docker integration flags; the Phase 4
  integration was run separately. The final Phase 3 warehouse audit remains
  unchanged.

## Remaining Phase 4 work

The broader API contract includes factory/instrument/measurement lists,
data-quality views, paginated anomaly queries and queued anomaly/model jobs.
Those endpoints and the optional model tool adapter are not implemented.
Report generation/versioning and PostgreSQL certificate import are still
outside this workflow slice. Therefore Phase 4 is **not yet accepted**.
The local bearer token is intended for a single trusted developer environment,
not a production security model. PostgreSQL integration does not by itself
validate real operator identity, deployed authentication, end-to-end freshness
or real manufacturing evidence quality.

## Reproduce

In `<LOCAL_PROJECT>`, with Docker Compose running and `.env` configured:

```powershell
uv pip install --python .venv\Scripts\python.exe -e '.[test,api]'
./scripts/migrate_workflow.ps1
.\.venv\Scripts\python.exe -m pytest -q tests/test_workflow.py -p no:cacheprovider
$env:OPTITRACE_WORKFLOW_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_workflow_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_WORKFLOW_INTEGRATION
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

For a local server, set `OPTITRACE_POSTGRES_DSN`, `OPTITRACE_API_TOKEN`,
`OPTITRACE_API_ACTOR_ID` (an active operator UUID), and optionally
`OPTITRACE_API_FACTORY_IDS` and `OPTITRACE_API_ROLES`, then run
`uvicorn services.api.app:app --host 127.0.0.1 --port 8000`.

Interview topics: idempotency under concurrent retries, optimistic locking,
transactional audit, separation of screening from human approval, and why a
no-model investigation draft cannot justify a maintenance action.
