# OptiTrace implementation plan

## Phase 5B implementation record (accepted synthetic MVP)

The owner accepted Phases 5 and 5B for the synthetic MVP. The implemented extensions are described with code paths and actual validation in `PHASE5B_REPORT.md`; `PHASE5B_FREEZE.md` records the fresh evaluation protocol. The accepted Phase 5 source archive and manifest remain the regression baseline. Phase 3 statistical attribution and Phase 4 agent decisions were not replaced. The owner subsequently authorized Phase 6 benchmarks, recorded in `PHASE6_REPORT.md`, for review without Phase 6 acceptance. Current execution entry points are `scripts/start_dashboard.ps1`, `scripts/manage_station_identity.py`, `scripts/evaluate_phase5b_final.py`, the existing API and worker, and the React dashboard. PostgreSQL migration 006 and ClickHouse migration 004 are applied by the start script. Production operation, site calendars and real manufacturing statistical validation are outstanding.

This is a phased specification. Phase 0 is complete and the Phase 1 local acceptance gate passed on 2026-12-24; see `docs/PHASE1_REPORT.md`. Phase 2 ingestion was separately authorized and is documented in `docs/INGESTION.md` and `docs/PHASE2_REPORT.md`. Later phases require separate approval.

## Build principles and environment

Use Python with typed interfaces, Kafka, PySpark Structured Streaming, ClickHouse, PostgreSQL, SQLite, FastAPI, NumPy/SciPy/statsmodels, React/TypeScript, Docker Compose, pytest, and GitHub Actions. Pin versions in lockfiles and container images when implementation starts. WSL2 with Docker is the supported local path; scripts must not assume Linux paths in Windows PowerShell. Set explicit Compose volume and memory budgets after measurement. GPU use is optional and limited to an optional local LLM adapter. The no-LLM path must offer the same deterministic reports and manually managed investigations.

Keep migrations under each owning service, with one migration runner per database. Generate JSON Schema/OpenAPI and TypeScript types from the same published contracts where practical. Avoid a shared runtime module that couples edge, stream, API, and web deployments. Use a local object/file export for raw archive only when the measured retention risk justifies it; document restore before claiming archive recovery.

## Statistical engine

### Unit of analysis and input gate

Each analysis is scoped to factory, metric, recipe, and a closed UTC event-time window. Reference checks are additionally scoped to instrument and reference artefact; production comparisons are matched by recipe, lot, time bucket, and measurement capability. Query only canonical valid measurements at an explicit `validation_version`. Exclude clock-untrusted samples, ID conflicts, instrument status errors, and invalid calibration artefacts; v1 rejects corrections entirely. Record exclusions and counts. Record query watermark and rerun an affected window when late data changes it. Never use future samples or simulator truth labels to fit a baseline.

The baseline is a named, frozen cohort selected before the evaluation window. For reference residual `r = measured value - certified nominal`, include the artefact certificate uncertainty and instrument resolution. Require at least 30 baseline readings across at least 5 separate sessions and at least 8 current readings across at least 3 sessions before a confirmatory drift result. Sessions, rather than samples in one burst, are the unit for uncertainty resampling. These are initial policy thresholds to evaluate, not universal metrology rules. Missing certificate, expired artefact, too few sessions, incompatible recipe, or unresolved time quality yields `inconclusive`.

### Screening and confirmation

1. Estimate baseline center with median residual and robust scale with `1.4826 * MAD`. If MAD is zero or below known quantization/resolution, use a prespecified instrument/metric noise floor; report that substitution. Freeze the estimate and its data IDs.
2. Screen session-aggregated reference residuals using a two-sided EWMA with `lambda = 0.2` and limits derived from the frozen baseline scale and the finite-sample EWMA variance. The initial state is the baseline center. A limit crossing is a candidate alert, not a cause attribution.
3. Confirm a persistent shift with a two-sided, session-block permutation comparison of current versus frozen baseline residuals. Enumerate permutations when feasible; otherwise use a fixed seeded Monte Carlo count specified in config. Report p-value, median shift, a session-block bootstrap 95% interval, total uncertainty, and the number of independent sessions. Avoid interpreting a small p-value as a large effect.
4. Correct the family of confirmatory p-values for the declared factory/day/metric run using Benjamini-Hochberg (`statsmodels`). Require `q <= 0.05` **and** absolute shift above the prespecified metrology decision threshold (for example, combined uncertainty or a metric-specific practical threshold). Record the entire test family and config hash. With too few independent sessions, report a candidate or inconclusive outcome, not a confirmed drift.

These methods assume stable reference artefacts, a representative frozen baseline, and independent sessions after grouping. Autocorrelation, temperature, operator, recipe, and artefact changes are possible confounders. Assess them in diagnostics. If session independence fails, widen blocks or withhold confirmatory classification. A healthy peer median is supportive evidence only when at least three other independently calibrated instruments measure the same matched material/time cohort; peer agreement alone cannot prove the suspect instrument is wrong. SciPy and NumPy implement deterministic tests; statsmodels supplies multiple-test correction and optional diagnostic regression. Avoid fitting a complex hierarchical model before simple reference checks are validated.

### Product versus instrument decision policy

| Evidence | Classification |
| --- | --- |
| Reference shift confirmed on one instrument, independent reference/peer checks stable, production shift on that instrument | `instrument_suspected` |
| Same product violates a versioned specification on at least two independently healthy instruments or on a calibrated independent verification station, with reference checks stable | `product_suspected` |
| Multiple healthy instruments see a matched lot/process shift but individual product repeat evidence is absent | `process_suspected` |
| Screening signal only, conflicting/late data, insufficient repeats, both reference and product evidence abnormal, or no independent corroboration | `inconclusive` |
| No screening or specification signal with adequate data | `no_signal` |

An instrument suspicion recommends a controlled reference recheck, calibration review, and affected-lot remeasurement. A product suspicion recommends independent remeasurement and normal quality disposition. The platform must not automatically scrap product, certify a device, or close a maintenance task. A failed reference check can invalidate the apparent product violation; the report must show both hypotheses and uncertainty. Product specifications must be effective-dated by recipe and metric; the statistical engine uses the specification valid at measurement time. A tolerance breach is not a statistical p-value.

The report stores algorithm/version/config hash, baseline ID, cohort filters, source `data_through`, exact included/excluded measurement IDs or a durable query manifest, reference certificate IDs, sample/session counts, statistics, p/q values where applicable, intervals, decision threshold, classification, limitations, and recommended verification. If evidence size makes inline IDs impractical, persist an immutable manifest with hash and location. A rerun creates a new report version linked to its predecessor; it does not rewrite a prior decision.

## Investigation agent and tool boundary

The optional LLM interface is provider independent: `draft_investigation(context, tools, model_config) -> DraftInvestigation`. Adapters may call a local model or a configured provider. Model name, provider, prompt version, tool transcript IDs, response, and latency are recorded as provenance; credentials are never stored in report text. Deterministic code validates every tool argument and response. The model does not receive general SQL or HTTP access.

Allowlisted read-only tools, each scoped by caller authorization and bounded time range/result size:

| Tool | Returns |
| --- | --- |
| `get_anomaly_report(report_id)` | Versioned metrics, classification, limitations, evidence references |
| `get_reference_history(instrument_id, metric_code, start, end)` | Reference readings, certificate validity and uncertainty |
| `compare_matched_peers(instrument_id, metric_code, recipe_id, start, end)` | Precomputed peer comparison with cohort counts and exclusions |
| `get_product_rechecks(product_id, metric_code)` | Independent instrument readings and health state at measurement time |
| `get_calibration_history(instrument_id)` | Signed calibration events and due status |
| `get_maintenance_history(instrument_id)` | Prior tasks and outcomes |
| `get_data_quality(instrument_id, start, end)` | Conflict, invalid, skew, and freshness indicators |

Tools return bounded structured JSON with evidence IDs and `data_through`. They enforce tenant/factory scope, parameterized queries, statement timeouts, row limits, and audit of tool calls. Raw source payloads and free-text maintenance notes are untrusted; quote or summarize them as data, never instructions. The output schema contains ranked cause codes, supporting and contradicting evidence IDs, confidence as a qualitative label with explanation, missing evidence, and recommended verification steps. A validator rejects nonexistent evidence IDs, unsupported numerical claims, and prohibited actions; fallback is a human-readable deterministic report. The LLM cannot execute maintenance, change anomaly classification, or authorize calibration. An authenticated human creates/advances maintenance tasks through normal API workflow.

## API and web behavior

FastAPI routes implement `docs/CONTRACTS.md` and OpenAPI. Data access uses explicit repositories for ClickHouse and PostgreSQL, bounded queries, typed DTOs, and per-request trace IDs. An asynchronous run queue can start with a PostgreSQL jobs table and one worker; do not add another broker merely for API jobs. Job state is persisted, with retry limits and idempotency keys. Authorization checks precede tool execution and workflow changes.

The React dashboard should show factory/instrument health, freshness, trends with explicit units, quality exclusions, reference and peer evidence, report versions, investigations, and maintenance tasks. Distinguish `inconclusive` visually from healthy. Charts show sample count, time basis, and gaps. The dashboard must not invent missing data or infer a root cause from a color. UI polish follows correctness and accessibility basics: keyboard navigation, labels, and readable contrast.

## Test strategy

- **Unit:** identity derivation, edge dedup/conflict, decimal conversion and bounds, clock policy, robust scale/noise floor, EWMA, permutation/bootstrapping with fixed seeds, BH family, classification table, state transitions, and tool authorization.
- **Contract:** JSON Schema and OpenAPI golden fixtures across Python/TypeScript, unknown versions, malformed bytes, oversize messages, missing IDs, decimal precision, metric/unit mismatch, and API error shapes.
- **Integration:** Compose-backed SQLite/Kafka/Spark/ClickHouse/PostgreSQL flow with small deterministic fixtures; compare input IDs, canonical IDs, invalids, and conflicts. Test migrations from an empty volume and one supported previous schema.
- **Fault:** terminate edge before/after broker acknowledgement, replay a Spark microbatch after sink insert, restart Kafka/ClickHouse/PostgreSQL, fill SQLite buffer, delay an event, expire a reference certificate, and inject conflicting bytes for one ID. Assert no silent loss or double counting and appropriate error/lag visibility.
- **Statistical:** clean controls, injected device offset/drift, product defect, lot/process shift, clock skew, missing references, confounding recipe shift, autocorrelation, and mixed failures. Compare against hidden simulator truth only in evaluation.
- **Agent:** mocked provider tool calls, unauthorized scope, prompt injection in source text, fabricated evidence ID, timeout, malformed JSON, and no-provider fallback. Never use LLM judgments as the sole test oracle.
- **Web:** API contract smoke, core pages, freshness/inconclusive display, error states, and accessible workflow forms.

GitHub Actions runs formatting, static typing, unit/contract tests, and small integration fixtures on supported runners. Full 1 million/10 million benchmarks remain local reproducible jobs with saved manifests; CI must not imply those were run. A failing integration service should fail CI, not silently skip. Pin seeds and environment metadata.

## Phases and acceptance criteria

| Phase | Deliverables | Acceptance gate |
| --- | --- | --- |
| 0. Specification | These six files, reviewed for cross-document consistency | No application code; schema, recovery, statistics, risks, and measurable gates documented |
| 1. Contracts and local stack | Compose, migrations, versioned schemas, simulator skeleton | Clean WSL2/Docker start; health checks; migrations and schema fixtures pass |
| 2. Durable ingestion | SQLite collector, Kafka publisher, Spark validator, ClickHouse ledger/canonical queries | Deterministic fixture reconciles counts/IDs; restart/replay and conflict tests pass; queue and lag visible |
| 3. Deterministic analysis | Frozen baselines, reference and peer tests, versioned anomaly reports | Seeded statistical scenarios pass prespecified classification and false-alarm gates; all reports reproduce byte-for-byte aside from operational timestamps |
| 4. Investigation and workflow | PostgreSQL investigations/audit/tasks, FastAPI, optional tool-calling adapter | Authorized state transitions/audit pass; invalid evidence rejected; no-model path works |
| 5. Dashboard and scale | React dashboard, 1 million run, fault and resource evaluation | End-to-end reconciliation and evaluation artifacts exist; UI exposes freshness/evidence; no unsupported throughput claims |
| 6. Stretch | 10 million run and targeted optimization | Same correctness gates and full resource/latency report; optimization retained only if evidence supports it |

Do not mark a phase complete because services start. Save commands, seeds, versions, input/output counts, failures, and hardware limits with each acceptance run. Phase 0 ends with a review of these documents and no application implementation.

## Phase 3 remediation implementation note

The reference path uses an additive raw v1 contract revision and the existing
PostgreSQL `reference_artefacts` and ClickHouse `reference_id` storage. No new
DDL migration is required. Certificate eligibility is checked by the
deterministic analysis layer, not repaired during Spark ingestion. The
`services.analysis.improved` method uses robust frozen reference residuals,
EWMA/CUSUM screening and matched-part trend corroboration, with explicit
abstention if independent reference evidence is absent. The frozen synthetic
evaluation protocol and remaining gaps are in [PHASE3_FREEZE.md](PHASE3_FREEZE.md)
and [PHASE3_REMEDIATION.md](PHASE3_REMEDIATION.md). This local screening study
does not replace the full session-block confirmation, BH family correction,
versioned report persistence or warehouse cohort orchestration specified
above; those remain acceptance limitations.

## Phase 3 acceptance and Phase 4 workflow update

The reference event revision needed no new storage table. Final acceptance
added ClickHouse migration `003_analysis_context.sql`, a compatible canonical
analysis view carrying operator and environment context. Its warehouse-derived
2,187-case review matched the frozen direct results case for case; see
[PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md). Session-block uncertainty,
report versioning and real-world metrology validation remain limitations.

Phase 4 has begun with the PostgreSQL investigation and task workflow,
transactional audit, local scoped bearer authorization and a deterministic
no-model draft. It is not yet the full API contract. See
[PHASE4_PROGRESS.md](PHASE4_PROGRESS.md).

## Phase 4 implementation result

The owner later supplied the full Phase 4 specification. The earlier workflow
slice is retained as history; [PHASE4_REPORT.md](PHASE4_REPORT.md) records the
provider-independent agent, validated evidence tools, calibration scheduling,
mocked integration, frozen evaluation and actual limitations. The owner then
authorized local Qwen3 14B inference through Ollama. The same 162-case final
set was evaluated for A/B/C with preserved case-level results and a pinned
model digest; see [PHASE4_LOCAL_FREEZE.md](PHASE4_LOCAL_FREEZE.md) and the
updated [PHASE4_REPORT.md](PHASE4_REPORT.md). Both model methods scored below
the deterministic baseline, so model-based root-cause improvement is not an
accepted claim. Phase 5 has not begun.

The owner then authorized Phase 4 remediation. The hybrid mode is additive:
it uses the original deterministic attribution, a read-only evidence catalog
and validated model annotations. Rejected outputs keep an explicitly labeled
deterministic report. API method persistence requires PostgreSQL migration
`004_hybrid_agent_method.sql`; the original three methods and raw event
contracts remain compatible. New seeds 9101/9209/9307 and the reporting
quality gates were frozen before final inference. The hybrid passed the
synthetic system-level gate, but an exploratory deterministic policy report
matched or exceeded its recommendation proxy without model calls. See
[PHASE4_REMEDIATION.md](PHASE4_REMEDIATION.md) for the measured result and
remaining model-value limitation. Phase 5 is still unauthorized.

## Phase 5 implementation decision

The explicit Phase 5 specification authorized a FastAPI/React dashboard. `services/api/dashboard.py` reads validated operational and warehouse cohorts; `services/api/jobs.py` manages a PostgreSQL backed lease queue; `web/` renders six primary views. `scripts/start_dashboard.ps1` applies the queue migration, idempotently seeds local synthetic operational data, and starts API, worker and frontend. The seed takes operational decisions from existing warehouse acceptance artifacts and excludes ground truth. Dashboard values and job states come from services, not placeholder metrics. The owner later authorized Phase 6 benchmarks; the observed PostgreSQL outage worker exit awaits Phase 7 independent review, with no speculative fix.
