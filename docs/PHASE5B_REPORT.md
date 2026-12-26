# Phase 5B implementation and acceptance report — synthetic MVP

**Status:** The owner accepted Phase 5B for the **synthetic MVP** after reviewing the implementation and final evaluation. Feature development for this synthetic MVP is complete. Phase 6 remains unauthorized. All results below concern synthetic measurements; no real manufacturing validation is claimed.

## Owner acceptance decision

The accepted capabilities are Cp/Cpk, station identity normalization, missing-metadata handling, schema validation, scheduled calibration alerts and dashboard-to-source reconciliation. Forecasting is retained as an **experimental, read-only** diagnostic. It cannot automatically trigger maintenance; its missed tolerance crossings, abstentions and all unfavorable results below remain part of the accepted record. The unsuccessful change-point experiment is preserved and excluded from operational attribution, alerting and maintenance decisions. This acceptance authorizes no additional statistical or model tuning.

The accepted Phase 5 source archive and SHA-256 manifest remain the regression baseline. All 25 Phase 3/4 evaluation files still match that manifest; the Phase 5B final evaluation remains at SHA-256 `be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa`, and the inspected Phase 5B development diagnostic remains preserved. No prior source snapshot or evaluation artifact was replaced.

## Scope and reuse

| Requirement | Delivered and reused behavior |
| --- | --- |
| Process capability | `services/analysis/capability.py` calculates Cp and Cpk against recorded engineering specifications. It reuses the Phase 3 Individuals/moving-range sigma and control screen. The API and Statistical analytics view show sample size, units, specifications, stability outcome and an explicit reason when indices are withheld. |
| Instrument identity | The edge SQLite registry stores canonical instruments and exact source/factory/vendor aliases, preserving the original source identifier and an audit of registrations, conflicts and named human resolutions. Unknown and ambiguous aliases quarantine; no fuzzy merge is attempted. |
| Missing metadata | Opt-in simulator defect rates cover operator, batch, instrument, unit, environment, calibration reference and station alias. Version 2 permits absent optional operator, batch and environment fields; missing identity, unit and required reference context quarantine. No missing value is invented. Ingestion health shows completeness counts. |
| Schema drift | Raw V1 remains accepted. V2 adds explicit optional metadata and source provenance. Normalization dispatches by version, rejects unsupported/breaking changes with a reason, stores the original payload and shows schema incidents. Compatible additional firmware metadata is bounded by the V2 contract. |
| Calibration scheduling | The existing PostgreSQL worker runs a deterministic recurring scan with an advisory transaction lock, daily run ledger, retry after partial evidence outage, unique alert fingerprints, and audit events. It checks certification expiry, overdue tasks, missing verification and pending assignment. It never approves or executes maintenance. |
| Forecasting | Reference-residual forecasts compare last value, historical mean, linear trend and fixed-alpha exponential smoothing. Chronological selection and held-out rolling-origin scores are exposed. Forecasts remain an **experimental, read-only advisory diagnostic**; observed breaches, abrupt jumps, sparse history and irregular cadence abstain. |
| Change point | Phase 3 EWMA and CUSUM remain intact. An experimental retrospective onset estimator was evaluated with fresh seeded data but is **not exposed in the operational API** because clean false alerts were too high. |
| Reconciliation | Live integration fixtures compare independent ClickHouse/PostgreSQL counts, filters, summaries, statuses and pagination to API responses, including duplicates, conflicts, late events, quarantine and missing optional metadata. Playwright compares rendered values with actual API responses. |

The accepted Phase 3 attribution, Phase 4 agent behavior and Phase 5 investigation queue are reused. No second statistical implementation or new infrastructure service was introduced.

## Data contracts and operations

`contracts/raw_measurement.v2.schema.json` adds nullable optional metadata and source alias provenance while leaving V1 unchanged. The collector accepts exact aliases only after a canonical instrument is registered in the same factory. `scripts/manage_station_identity.py` records deliberate mappings. Original source IDs and raw payloads survive the edge and warehouse path. Breaking values, unsupported versions, missing required fields and unverified aliases are quarantined with distinct reasons. Version 2 canonical rows use the existing analytical field layout; the raw schema version remains recorded. PostgreSQL migration 006 adds one-sided engineering specs, configured residual tolerances, scheduler run and alert tables. ClickHouse migration 004 adds `canonical_analysis_v2` with recipe context without changing the frozen Phase 3 `canonical_analysis_v1` view. Both migrations are applied by `scripts/start_dashboard.ps1`.

The new authenticated dashboard routes are `GET /dashboard/instruments/{id}/capability?metric_code=...&start=...&end=...`, `GET /dashboard/instruments/{id}/forecast?metric_code=...&start=...&end=...&horizon_steps=1..30`, and `GET /dashboard/calibration-alerts?limit=...&offset=...`. Existing bounded time/factory filters apply to ingestion metrics. Forecast response includes `classification=forecast_only_not_confirmed_drift`. A missing specification or tolerance yields an explicit unavailable result. The synthetic seed records a specification for recipe R01 and per-instrument reference tolerances; these are demonstration engineering inputs, not derived control limits or validated factory requirements. The documented start script reapplies migrations safely and rejects occupied API/web ports, so it cannot silently print the wrong Vite URL.

For metadata: measurement identity, factory, instrument, metric, value, unit, device and collector time are ingestion-required. Operator, batch and environment may be absent in V2 and remain null. A reference event needs a valid certification reference for reference residual analysis. Capability needs same-metric and same-recipe values, an engineering specification and a stable reference period. Gauge R&R needs matched part/operator/repeat structure; paired agreement needs matched parts and station identities; environmental regression needs observed covariates. When required analysis evidence is missing, the relevant service withholds the conclusion or reports its limitation.

## Statistical assumptions and results

Cp/Cpk use within-process sigma from average two-point moving range divided by 1.128. Cp needs both LSL and USL; one-sided specifications yield Cpk only. The input must represent a single process/recipe with stable, approximately independent observations and a previously selected stable baseline. At least 30 study readings and 20 baseline readings are required. A Phase 3 control signal or eight-point run withholds indices; zero moving-range variance also withholds them. Measurement-system variation, non-normal tails, subgrouping choices and specification provenance limit interpretation. The seeded instrument W00728 returned `unstable`, so its dashboard does **not** present a reliable Cp/Cpk. Control limits and engineering specifications are separately labeled.

The first Phase 5B evaluation (`data/phase5b/fresh_evaluation.json`) is retained as an inspected **development diagnostic**. It exposed a conflation of already observed tolerance breaches with future crossings; the forecast now explicitly returns `observed_tolerance_breach`. `docs/PHASE5B_FREEZE.md` recorded methods, seeds and criteria before the next run. The untouched Phase 5B final synthetic artifact is `data/phase5b/fresh_evaluation_v2.json`, with individual cases.

Final forecasting evaluated 120 cases: 40 steady, 40 gradual trend and 40 abrupt bias. The method was available for 64 (35 mean, 25 linear, 4 last). It withheld 56 (46 already observed tolerance breaches, 10 abrupt changes). On eligible held-out rolling origins, one-step MAE was 0.04454 last observation, 0.07818 historical mean, 0.03533 linear and 0.03497 exponential smoothing. Five-step MAE was 0.04497, 0.08322, 0.03485 and 0.03681 respectively. At the five-step backtest horizon, false warnings were 17 for last, 0 for mean, 3 for linear and 3 for smoothing; crossing misses were 34, 65, 56 and 36. For five future points after each eligible history, the **selected** method yielded 13 true-positive crossings, 14 missed crossings, 37 true negatives and zero false positives. These results do not establish a superior maintenance decision policy: available cases are selected by data-quality guards, the future event sample is small, and a predicted crossing is advisory only. The no-future-data rule is enforced at each backtest origin. No calibrated prediction interval is claimed.

The fresh change-point diagnostic used 60 clean and 120 abrupt synthetic cases. The existing fixed Phase 3 CUSUM alert detected all 120 abrupt cases, with median delay 2.5 observations; retrospective onset median absolute localization error was 1 observation. It also alerted on 30% of clean cases. This is unsuitable for an independent operational onset alert, so no change-point route or automatic action was added. The result is preserved, not threshold-tuned to look favorable.

## Final Phase 5B acceptance review

This review inspected the implementation, tests and saved evaluation. It added no algorithm, parameter change or feature and did not tune against the final dataset. The Phase 5B final evaluation file SHA-256 remains `be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa`.

### Implementation and validation status

| Capability | Review finding | Evidence and limit |
| --- | --- | --- |
| Cp/Cpk | Implemented and unit validated. | Three tests include a manually calculated two-sided example, a one-sided specification and unstable/insufficient/zero-variance outcomes. Live seeded W00728 is correctly reported `unstable`, with no reliable index displayed. No real process capability claim follows. |
| Station identity normalization | Implemented at the edge, with explicit resolution. | A test maps **three** spelling variants to one registered instrument, keeps the same alias distinct in a second factory, blocks **one** duplicate and **one** conflicting registration, requires named resolution and verifies **10** audit decisions. A separate unknown alias quarantines. No population-level mapping accuracy study exists. |
| Missing metadata | Implemented for opt-in synthetic defects and V2 nullability. | A reproducible 1,500-measurement plus 144-reference defect fixture generated 1,644 missing operator IDs, 1,500 missing batch IDs and 1,644 missing environmental readings; required-field defects included 168 missing instrument IDs and 177 missing units. Defect classes overlap, so counts must not be added. Among its first 100 production events, **72 remained valid and 28 quarantined**. The fixture also generated 14 missing calibration references and 168 unknown aliases. This is test coverage, not an estimate of factory defect rates. |
| Schema drift | Implemented with V1 compatibility and explicit V2 dispatch/quarantine. | Unit cases verify **six** breaking changes (unsupported version, missing unit, changed numeric type, changed unit, unexpected null and renamed field) and compatible V1/V2 optional metadata and firmware extension. The live Kafka/Spark/ClickHouse test sent **two** events: one valid V2 event reached canonical analysis and one unsupported-version event reached quarantine. There is no upstream-vendor field-change survey. |
| Scheduled calibration jobs | Implemented in the existing durable worker. | Unit coverage checks **four** simultaneous alert types, an expired certificate, factory-local date handling and certificate-qualified verification. A live test checks two concurrent scans, repeat idempotency, unique fingerprints and recovery from an expired run lease. The scheduler writes alerts and audit records only; human maintenance approval remains separate. |
| Forecasting/backtesting | Implemented, but experimental. | Five unit tests cover temporal predictions, simple-baseline selection and abstention. The saved final synthetic evaluation contains 120 cases and rolling-origin MAE/RMSE at one, three and five readings. This does not establish calibrated maintenance warning performance. |
| Dashboard/source reconciliation | Implemented for a mixed live fixture and browser view. | One six-attempt fixture contains **five validation-valid attempts and one quarantined attempt**; one repeated delivery and a two-payload conflict leave **two canonical measurements** from the fixture, with all six attempts late. The test independently queries ClickHouse and PostgreSQL for selected counts, means, statuses, filters and pagination, and compares API results. Two Playwright workflows passed; the Phase 5B workflow compares rendered values to live API responses. This is focused reconciliation, not an exhaustive consistency proof. |

### Forecasting denominators and decisions

The frozen final dataset contains **120** cases: 40 steady, 40 gradual-trend and 40 abrupt-bias. **64** produced forecasts (**53.33% coverage**); **56** abstained (**46.67% abstention**): 46 because the last observation had already reached the tolerance and 10 because an abrupt step violated forecast assumptions. By scenario, available counts were 37/40 steady, 24/40 trend and 3/40 abrupt. The 10 abrupt-step abstentions include three steady and four trend cases; the guard is conservative and imperfect.

Regenerating only the frozen seeds' five future truth values for this review shows **80 actual future tolerance crossings among all 120 cases**. **27** occurred among the 64 eligible forecasts; the other **53** were in abstained cases (46 already breached at the last observation, seven flagged for abrupt change). The saved final evaluation's eligible-case confusion counts are **13 true positives, 0 false positives, 14 false negatives and 37 true negatives**. Thus eligible-case **precision = 13/13 = 100%** and **recall = 13/27 = 48.15%**. The 0/37 clean eligible cases with a warning is a small, selected sample; it is not evidence of a reliable zero false-warning rate. If every abstention is counted as no *forecast* warning, only 13/80 = **16.25%** of all future crossings received a forecast warning. This last number is not the sensitivity of the whole measurement-monitoring system: an already observed tolerance breach belongs in a direct measurement check, not a prediction.

The following are **held-out rolling-origin test scores conditional on the 64 eligible histories**. Each method saw the same origin-target pairs at a given horizon; a pair is not an independent instrument case. Historical mean and last observation are the simple baselines. Lower MAE/RMSE is better. A horizon is a number of future reference readings, not a guaranteed calendar duration.

| Method | Horizon (readings) | Origin-target pairs | MAE | RMSE | MAE versus last value |
| --- | ---: | ---: | ---: | ---: | ---: |
| Last observation | 1 | 960 | 0.044545 | 0.055407 | baseline |
| Historical mean | 1 | 960 | 0.078184 | 0.104365 | 75.5% worse |
| Linear trend | 1 | 960 | 0.035334 | 0.046478 | 20.7% lower |
| Exponential smoothing (alpha 0.3) | 1 | 960 | 0.034967 | 0.043455 | 21.5% lower |
| Last observation | 3 | 832 | 0.044162 | 0.055911 | baseline |
| Historical mean | 3 | 832 | 0.080822 | 0.108394 | 83.0% worse |
| Linear trend | 3 | 832 | 0.035515 | 0.046989 | 19.6% lower |
| Exponential smoothing (alpha 0.3) | 3 | 832 | 0.036269 | 0.044842 | 17.9% lower |
| Last observation | 5 | 704 | 0.044970 | 0.056262 | baseline |
| Historical mean | 5 | 704 | 0.083216 | 0.111317 | 85.0% worse |
| Linear trend | 5 | 704 | 0.034851 | 0.045995 | 22.5% lower |
| Exponential smoothing (alpha 0.3) | 5 | 704 | 0.036811 | 0.045740 | 18.1% lower |

The one-step selection rule chose mean for 35 eligible cases, linear for 25 and last value for four; smoothing won none as the deployed selector despite its low pooled error. Pooled method error is **not** the error of the case-by-case selected policy. The five-reading selected-policy future crossing counts above are the appropriate warning result. At the five-step rolling test horizon, per-origin false warnings were last 17, mean 0, linear 3 and smoothing 3; crossing misses were 34, 65, 56 and 36 respectively. The historical mean's zero warnings reflect failure to warn on all 65 crossings at that horizon, not superior detection.

**Decision:** Keep forecasting **experimental** within the read-only statistical dashboard. It may help an engineer decide which reference measurements to collect next, but is not validated for operational alerting, calibration scheduling or maintenance decisions. The existing API identifies it as `forecast_only_not_confirmed_drift`; the current UI labels it advisory only and says it cannot authorize maintenance. The scheduling worker and maintenance recommendation path do not consume forecast outputs. This decision reflects 48.15% eligible-case recall, 46.67% abstention, a small selected synthetic cohort, sparse/irregular real dashboard reference histories, arbitrary synthetic tolerance inputs, no calibrated uncertainty intervals and no real manufacturing validation. Chronological backtesting uses only prior readings at each origin; eligibility screening is conditioned on the full observed history, so the pooled test errors apply only to histories passing those guards. A future operational use would require a new, prospectively frozen evaluation and human review.

The unsuccessful change-point diagnostic remains saved as **180 individual synthetic cases**: 60 clean and 120 shifts. It detected 120/120 injected shifts with median delay 2.5 observations and median onset localization error one observation, but alerted on **18/60 clean cases (30%)**. The retrospective onset method has no dashboard/API decision route and is not used by the scheduler or attribution engine. Frozen Phase 3 EWMA/CUSUM behavior is unchanged. No threshold was adjusted after seeing this result.

### Default-suite infrastructure skips and Phase 6 checks

The latest default `pytest -q -rs` run reported **96 passed and 13 opt-in skips**. A skip is not a pass. The acceptance evidence includes separate live executions of the nine non-isolated checks below; the four isolated Compose migration checks remain unexecuted in this phase.

| Default-skipped check | Phase 5B execution | When to run during an authorized Phase 6 |
| --- | --- | --- |
| Phase 3 canonical warehouse integration | Passed in the 11-check live regression | After changes to ClickHouse views or statistical evidence reads. |
| Phase 4 workflow integration | Passed in the 11-check live regression | After authorization, maintenance or audit changes. |
| Phase 5 dashboard integration | Passed in the 11-check live regression | After dashboard API or investigation job changes. |
| Phase 2 fault recovery | Passed separately earlier in Phase 5B | In an isolated/disruption-tolerant stack after collector, stream or restart changes. |
| V1 reference ingestion | Passed separately earlier in Phase 5B | After reference contract, Spark or quarantine changes. |
| Phase 5B migration | Passed in the four-check live run | After specification, tolerance or alert DDL changes. |
| Phase 5B reconciliation | Passed in the four-check live run | After dashboard aggregation, filter or pagination changes. |
| Phase 5B V2 stream ingestion | Passed in the four-check live run | After V2 contract, adapter, Spark or canonical-view changes. |
| Phase 5B scheduler integration | Passed in the four-check live run | After recurring-job, concurrency or alert changes. |
| Four `test_migrations_integration.py` checks: rerunnable migrations/constraints, canonical deduplication, global conflicts and Kafka partitions | **Not rerun** against the active demo; they create/remove test volumes and require free ports. | Run all four on an isolated Compose project before Phase 6 acceptance, and after infrastructure or migration changes. |

**Scheduled Phase 6 validation gate (not executed yet):** On a free-port, isolated Docker Compose test stack, run all four `tests/test_migrations_integration.py` cases: `test_migrations_are_rerunnable_and_constraints_exist`, `test_canonical_view_deduplicates_and_excludes_conflicts`, `test_multiple_unique_events_and_merges_preserve_global_conflicts`, and `test_raw_topic_has_24_partitions`. Set `OPTITRACE_INTEGRATION=1` and run `.\.venv\Scripts\python.exe -m pytest -q tests/test_migrations_integration.py`. The fixture creates its own Compose project and removes its own test volumes; reserve this check for an explicitly authorized Phase 6 validation session with free host ports. These older checks cover the core migration and broker contract; the Phase 5B migration check already passed separately. Record actual Phase 6 outcomes rather than treating this schedule as a passing result.

The review reran 15 focused Phase 5B unit tests (all passed) and the full Python suite (96 passed, 13 default opt-in skips). The prior live integration, frontend and browser results above remain the implementation validation record; this review did not silently count default skips as live passes.

### Preservation and status

The review rechecked all **25 Phase 3/4 evaluation artifacts** against the accepted Phase 5 SHA-256 manifest: **zero mismatches**. The accepted Phase 5 source archive and six screenshots remain preserved. The Phase 5B final artifact hash above matched its earlier recorded value. The initial Phase 5B development diagnostic and unsuccessful change-point result remain available. **The owner accepted the Phase 5B software implementation for the synthetic MVP; forecast prediction quality and change-point operational performance were not accepted as validated manufacturing decisions.** No Phase 6 work has begun.

## Verification

| Check | Actual result |
| --- | --- |
| Full Python suite | 96 passed, 13 opt-in infrastructure skips, one installed Starlette `TestClient` deprecation warning. |
| Phase 5B live PostgreSQL/ClickHouse/Kafka/Spark tests | 4 passed: scheduler concurrency/recovery, migration, source reconciliation, V2 stream/quarantine. |
| Earlier-phase live regressions | 11 passed: Phase 3 warehouse, Phase 4 workflow and Phase 5 API/dashboard. Phase 2 recovery and V1 reference streaming were also run earlier in this implementation and passed individually. |
| Frontend | Type check, lint, one component test and production build passed. |
| Browser workflows | 2 passed: Phase 5 investigation/approval and Phase 5B API-to-rendered-value comparison. |
| Accepted artifact integrity | All 25 Phase 3/4 evaluation file hashes and all six Phase 5 screenshot hashes match the Phase 5 acceptance manifest; accepted source archive SHA-256 is `b309ae16ac96a003aa56f31cbcd9bf716310868c4dbb9f20c7201fba690d1451`. |

The default-suite skips include opt-in database/stream checks that were run separately above and four older isolated Compose migration tests that create/remove test volumes and require free ports. Those four were not run against the active demo stack; run them on an isolated Compose project before deployment. The runtime checks here support local synthetic MVP review only.

## Reproduction

From `<LOCAL_PROJECT>`, with Docker Desktop and the existing local `.env` configured:

```powershell
.\scripts\start_dashboard.ps1
.\.venv\Scripts\python.exe -m pytest -q
$env:OPTITRACE_PHASE5B_INTEGRATION='1'; $env:OPTITRACE_PHASE5B_STREAM_INTEGRATION='1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_scheduler_integration.py tests/test_phase5b_migration_integration.py tests/test_phase5b_reconciliation_integration.py tests/test_phase5b_stream_integration.py
$env:OPTITRACE_PHASE3_INTEGRATION='1'; $env:OPTITRACE_WORKFLOW_INTEGRATION='1'; $env:OPTITRACE_PHASE5_INTEGRATION='1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_analysis_integration.py tests/test_workflow_integration.py tests/test_dashboard_integration.py tests/test_dashboard_api.py
.\.venv\Scripts\python.exe -m scripts.evaluate_phase5b_final --output data/phase5b/fresh_evaluation_v2.json
cd web
npm run typecheck; npm run lint; npm run test; npm run build
$env:PHASE5_E2E_TOKEN=$env:OPTITRACE_API_TOKEN; npm run e2e
```

Set `OPTITRACE_API_ACTOR_ID` to an authorized seeded operator for the approval browser workflow. The last evaluation command reproduces the deterministic case file; it is not a tuning step. `docs/PHASE5B_FREEZE.md` specifies its parameters.

## Remaining limitations and acceptance

Station aliases require explicit registry administration and do not infer physical equivalence. A source may omit optional metadata without being repaired, limiting operator, batch or environment analysis. The dashboard measures duplicate delivery attempts and canonical completeness, but Kafka lag is still unavailable unless separately measured. The scheduler uses a UTC date as its once-per-day run key and records each alert's factory-local date; site-specific holiday and shift calendars are not modeled. Alert acknowledgements/escalations and a dedicated operator UI for alias decisions are not implemented. The forecast uses evenly spaced reference readings and has no validated interval or real calibration tolerance study. Reconciliation fixtures exercise the local stack, not a production scale or real factory data. No Phase 3/4 evaluation was retuned. **Phase 5B is accepted only for the synthetic MVP under the owner decisions above.**
