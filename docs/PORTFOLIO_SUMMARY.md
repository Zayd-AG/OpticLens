# OpticLens portfolio summary

## One sentence

OpticLens is a local-first, synthetic optical manufacturing analytics platform that reconciles instrument events, presents deterministic statistical evidence, and keeps maintenance decisions under human control.

## Thirty-second explanation

Optical stations can drift while products, batches and environments also change. OpticLens collects vendor readings through a durable edge outbox, records deliveries and invalid events, and reconciles physical measurements in ClickHouse. A PostgreSQL-backed investigation worker screens bounded cohorts and produces evidence-linked reports. FastAPI and React expose quality, calibration and maintenance workflows. Local Ollama can explain validated evidence but does not own root-cause attribution. The project is a synthetic MVP, not a validated factory system.

## Two-minute technical explanation

Source adapters preserve the original event and assign a stable physical measurement identity. SQLite buffers readings while an edge host is offline. Kafka and Spark provide at-least-once transport, validation, alias normalization and quarantine. ClickHouse retains append-only attempts; canonical views distinguish repeat deliveries from changed material content. PostgreSQL stores instrument registry, reference certificates, anomaly reviews, durable investigation jobs, maintenance proposals, human decisions and audit entries. The worker has bounded lease/retry behavior and calls a fixed tool gateway, not arbitrary SQL or shell. Numerical analysis is deterministic. The dashboard separates statistical control limits from engineering specifications, and refuses unsupported agreement or capability estimates. The model adapter is provider-independent with Ollama as the default; the tested fallback records model failure explicitly. The release demo runs on a small isolated stack and shows ingestion through approval with synthetic data.

## Architecture and engineering decisions

See [architecture](ARCHITECTURE.md) and [material identity design](PHASE7B2_IDENTITY_DESIGN.md). The main tradeoffs were an append-only attempt ledger versus hiding duplicates, local single-node infrastructure versus cloud services, bounded scanner coverage versus pretending every cohort was reviewed, deterministic root-cause authority versus uncalibrated LLM labels, and a human approval gate versus automatic maintenance. Forecasts remain read-only and experimental. The rejected change-point detector is not used operationally.

## Verified results and limits

| Result | Scope |
| --- | --- |
| 1,000,000/1,000,000 canonical readings, zero duplicate canonical IDs | Phase 6 staged synthetic ingestion; stages were sequential and historical timestamps were used. [Artifact](../data/phase6/scale_1m_summary.json) |
| Mixed-route API p95 11,351.662 to 1,298.607 ms (88.6% lower) | Concurrency 16, same isolated direct-load warehouse, 60 requests per run. Historical before/after processes differ; not a production SLO. [Before](../data/phase7b/api_1m_corrected.json), [after](../data/phase7b/api_1m_cold16.json) |
| 60/60 functional million-ID API responses | Corrected direct-load fixture, one local concurrency-16 run. [Artifact](../data/phase7b2/api_1m_cold16.json) |
| 45/45 identity cases, 40/40 durable jobs with one persisted result, 16 proposals to one task | Isolated verification under specified tests; computation may repeat. [Verification](PHASE7C_VERIFICATION.md) |
| 172 Python tests passed, 19 skipped; 5 frontend component tests passed | Phase 8 clean copy after the approved agreement correction. Infrastructure-dependent skipped tests are separate from this result. [Release report](PHASE8_REPORT.md) |

Unfavorable evidence is part of the result. The experimental Phase 3 method reached 46/50 observable persistent-drift recall but only 70/243 overall drift recall in its separate synthetic population. The operational job workflow reached 67/162 exact-label accuracy (41.36%), 39.51% classification coverage and 60.49% abstention; its overall drift recall was 6/18. The scanner flagged 69/126 known faults and 2/18 clean cases, subject to a 500-cohort full-abort cap. Forecasting missed 14/27 eligible future tolerance crossings, and the change-point trial alerted on 18/60 clean cases. No independent LLM accuracy improvement was demonstrated. These populations and algorithms must not be combined into one accuracy claim. [Phase 3](PHASE3_ACCEPTANCE.md), [operational evaluation](PHASE7_REMEDIATION.md), [Phase 5B](PHASE5B_REPORT.md).

## Resume bullet candidates

Use only bullets that accurately reflect the person's own contribution. The source records owner decisions, AI-assisted implementation and independent verification; they do not establish sole authorship of every line.

- Built a synthetic, local-first measurement pipeline with SQLite buffering, Kafka/Spark validation and ClickHouse reconciliation; a staged run reconciled 1,000,000 canonical readings with zero duplicate canonical IDs.
- Implemented a durable PostgreSQL investigation queue with bounded leases and human-gated maintenance; isolated checks persisted one result for each of 40 jobs and reduced 16 concurrent proposals to one task.
- Improved a measured mixed-route dashboard API workload from 11.35 s to 1.30 s p95 at concurrency 16 on the same isolated warehouse, while preserving functional response validation.
- Developed a React/FastAPI quality dashboard that exposes control charts, reference residuals, evidence-linked investigations and explicit insufficient-evidence states.
- Evaluated deterministic and local-model investigation approaches on synthetic held-out cases, retained the negative AI result, and kept deterministic attribution authoritative.

## Role-focused variants

**Backend engineering:** Emphasize typed FastAPI routes, bounded queries, PostgreSQL job leasing and audit, API correctness, outage handling, authorization and idempotent maintenance proposals.

**Data engineering:** Emphasize source contracts, SQLite replay, Kafka/Spark validation, alias resolution, quarantine, append-only attempt ledger, material-content identity, ClickHouse canonical views and million-reading reconciliation.

**AI engineering:** Emphasize constrained tool calls, evidence ID validation, provider adapters, explicit deterministic fallback, token/latency measurement, held-out evaluation integrity and the lack of independent model accuracy gain.

**Full-stack engineering:** Emphasize React/TypeScript views backed by real APIs, loading/error/insufficient-evidence states, accessibility, browser workflow tests and analytical correctness across API and UI.

## Interview questions to prepare for

1. Why does an at-least-once delivery pipeline need separate physical identity, content identity and attempt identity?
2. What happens when a reading arrives late or the collector retries after an outage?
3. Why can a matched-part correlation be high while agreement is poor, and why must a station never be its own peer?
4. How does the worker recover a leased job without claiming exactly-once computation?
5. What evidence supports and limits the API p95 improvement?
6. Why did the LLM not become the root-cause authority?
7. What would be required before using forecasts or anomaly screening for real manufacturing decisions?

The owner set phase acceptance and architectural policy. Code and documentation were developed with AI assistance. Phase 7C independently verified specified results. Resume claims must be tailored to the individual's actual work and be defendable with the linked artifacts.
