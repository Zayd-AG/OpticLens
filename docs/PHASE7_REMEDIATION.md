# Phase 7B engineering remediation

**Status:** **Owner-accepted on 2026-12-26** together with Phase 7B.2 and Phase 7C, for a synthetic, local-first engineering portfolio project, not commercial production deployment. See the [acceptance record](PHASE7C_VERIFICATION.md#owner-acceptance). The findings and measurements below are preserved as recorded during Phase 7B; statements that work was pending describe that time. Started from accepted Phase 7A audit commit `5ad2df9a34e16027a9acd7e4bb654c4bcbfe7892`; both audit commits are intact. No Phase 8 work, commit, remote, push or historical rewrite was made. All work used the canonical `OpticLens` Git checkout; the original project remains a backup. All cases and workloads below are synthetic.

## Decision and release status

The operational root-cause authority is `services.agent.investigate.deterministic` over `ToolGateway` evidence loaded through `load_snapshot` by the PostgreSQL job worker. The Phase 3 `investigate_v2` implementation is a separately evaluated method. It is not called by the dashboard worker. Operational API methods `fixed_summary_llm` and `tool_calling_llm` are rejected; `hybrid` preserves deterministic attribution and labels invalid annotations as deterministic fallback. This was a Phase 7B implementation decision, accepted by the owner with this phase.

Release readiness was **not established** by Phase 7B alone. This report preserves the Phase 7B observations. Subsequent [Phase 7B.2 targeted remediation](PHASE7B2_REPORT.md) corrected M5 and tested active/result-persistence PostgreSQL interruptions, lease recovery, calibration recurrence and analytical scope limits in isolation. The scanner still raised reports for 2/18 clean synthetic cases and lacks production-scale validation. Actual CI and publication privacy approval remain outstanding. The owner has since accepted both phases with these limitations.

## Audit finding disposition matrix

`Reproduced` refers to the Phase 7A evidence unless the verification column gives a new Phase 7B run. Acceptance criteria in the final column are proposed technical gates, not owner acceptance.

| ID | Severity | Reproduction / root cause | Correction or deferral | Regression evidence / remaining acceptance gate |
| --- | --- | --- | --- | --- |
| H1 | High | Reproduced: unhandled PostgreSQL polling error killed worker; completion error could also escape via `fail()`. | Bounded retry/backoff, fenced completion, graceful stop, supervisor with log. | Isolated idle outage recovered in 9.353 s; queued job finished 5.857 s after restart with 1 run/1 attempt. **Still test active call, result commit, and supervisor process crash.** |
| H2 | High | Reproduced: numeric `device_time` raised in normalizer and blocked Spark checkpoint. | Per-record quarantine boundary, null Kafka value/header handling, safe text encoding. Sink errors still fail the batch. | Real isolated Kafka/Spark: 2 invalid + 1 valid, replay checkpoint unchanged and 1 canonical valid. Unit malformed variants pass. |
| H3 | High | Original after-1M query log showed 12 timeouts; global grouping and serialized cold requests. | Candidate-first metadata query; 15 s bounded cache with aligned default window; explicit 503 on warehouse outage. | Direct-load 1M isolated cold concurrency 16: 60/60 functional, mixed p95 1,298.607 ms; independent reconciliation passed. Different synthetic distribution from Phase 6. |
| H4 | High | Original benchmark counted HTTP 200 unavailable payloads as successes. | Functional status/schema/field checks; preserved original and wrote dated erratum. | Existing after-1M artifact has 12/12 ingestion-health functional failures at concurrency 16. New harness distinguishes HTTP and functional counts. |
| M1 | Medium | Reproduced: two worker lease losses exhausted ordinary attempts and left inconsistent state. | Separate lease-loss allowance, atomic exhausted-job cleanup and audit, completion idempotency. | Code and queued recovery verified; repeated forced lease expiries and concurrent workers still need an isolated fault test. |
| M2 | Medium | Reproduced: last pass on another metric hid earlier failure. | Metric-aware certification aggregation and agent evidence. | Unit mixed-metric tests and isolated PostgreSQL check returned `failed_calibration`. |
| M3 | Medium | Reproduced: scheduler emitted no failed-calibration alert. | New alert kind and metric-specific scheduling query. | Isolated failed metric produced exactly one open failed alert. |
| M4 | Medium | Reproduced: historical fingerprint prevented recurrence after resolution. | Alert episodes with `resolved_at`, source/metric episode keys and audit. | Isolated repeated day created no duplicate; pass on same metric resolved the failed alert. A fail-pass-fail episode remains to test. |
| M5 | Medium | Reproduced in audit: collector time contributes to both conflict hashes. Recollection can exclude a valid measurement. | **Deferred.** Correct fix needs a versioned global canonical identity migration that reconciles old/new hashes without weakening conflict detection. Do not replay source files after edge DB loss without original outbox. | Release blocker until old/new re-collection and changed-reading cases pass a real warehouse regression. |
| M6 | Medium | Reproduced: alias reassignment changed instrument-derived measurement UUID. | Compare source hash to prior outbox instrument; quarantine reassigned source for explicit correction; indexed lookup. | Alias reassignment test: one outbox reading, second ingestion quarantined. Does not retroactively repair prior duplicated data. |
| M7 | Medium | Reproduced: `csv.DictReader` extra column had a `None` key and aborted iteration. | Quarantine the one row with serialized source fields; continue later rows. | Three-row test: 2 accepted, 1 quarantined. Exact original CSV quoting is not retained in that quarantine representation. |
| M8 | Medium | Confirmed: oldest-first LIMIT 1000 silently omitted newest statistics. | Statistics refuses analysis at 1001 readings and asks for narrower window. | Bounded-cohort regression passes. Gauge/agreement still use their prior bounds and need the same explicit treatment. |
| M9 | Medium | Reproduced in audit: long stable windows are increasingly flagged unstable by cumulative rules. | **Deferred statistical change**; frozen methods and evaluations preserved. | New development design and independently frozen evaluation needed before altering capability stability logic. Do not call long-window Cp/Cpk reliable. |
| M10 | Medium | Reproduced: capability endpoint used baseline-only readings as study data. | Endpoint requires 8 readings after recorded baseline and passes current cohort to existing capability function. | Baseline-only endpoint regression returns insufficient evidence. |
| M11 | Medium | Reproduced: distinct click keys created duplicate open tasks. | Transaction advisory lock, existing-open-action reuse, partial unique index. | Isolated API end-to-end: two distinct keys returned one open task; unauthorized approval 403; repeat approval 409. Existing duplicates require human review before migration 009. |
| M12 | Medium | Reproduced: operational API could persist model-chosen cause. | Restrict operational report methods to deterministic and hybrid. Keep independent methods only in evaluation scripts. | Unit 422 checks and isolated persisted workflow test pass. |
| M13 | Medium | Confirmed: only demo seeding created anomaly reports. | Worker scans recent ingested canonical cohorts using existing Individuals control chart, stores inconclusive report/state atomically; no automatic maintenance. | Isolated scan created 86 reports and repeat scan 0; scanned-report-to-approval workflow passed. **2/18 clean cases reported**; bound and timeliness remain limits. |
| M14 | Medium / priority | Confirmed: Phase 3 `investigate_v2` 46/50 observable drift recall and Phase 4 frozen tools differ from worker. | Name `operational_rules_v1`; evaluate actual queued/persisted path on fresh cases; preserve old results. | 162/162 jobs completed, 67/162 accuracy, 6/18 instrument-drift recall; see below. No claim that Phase 3's 92% applies. |
| M15 | Medium | Confirmed configuration: continuous 1,000 offsets per 5 s gives a nominal 200/s ceiling; Phase 6 availableNow result differs. | Keep 1,000 default. Document non-equivalence. | Continuous 10,000-offset throughput/latency/recovery remains untested; no larger setting deployed. |
| M16 | Medium | Reproduced: Phase 6 probe let Qwen3 reasoning consume 256 tokens, unlike app. | Benchmark now sends `think:false` and app context/output budget, records finish and reasoning. | Three local generic probes stopped normally: 107/43/96 output tokens, 581/291/540 visible characters, zero reasoning characters. One real hybrid job persisted in 3.995 s. |
| M17 | Medium | Reproduced: CI omitted API extra at test collection. | Install `.[test,ingest,api]`; frontend typecheck/lint/test/build job. | Local suite and frontend checks pass. Actual GitHub Actions run not possible before publication. |
| M18 | Medium | Confirmed: programming errors and dependency failures were masked as 200 unavailable. | Log request ID/type, return 500 for unexpected bug and 503 for expected dependency outage; UI marks unavailable. | Unit tests distinguish outage from programming error; local read-only query succeeds. |
| L1 | Low | 004 migration had no ledger version. | 010 backfills 4 and records 10 after ordered migrations. | Isolated ledger is 1–10. |
| L2 | Low | Setup ran only first migration. | Ordered migration runners; dashboard start invokes runner. | All 10 PostgreSQL and 4 ClickHouse scripts applied and reran in isolation. |
| L3 | Low | Job cancellation, failure and retry lacked audit. | Added cancellation plus retry/failure audits. | Full unit suite; isolated audit row checks for every state transition remain pending. |
| L4 | Low | Integer-valued float `sample_seq` could skip identity check. | Deferred; schema-invalid floats are quarantined, but the extra identity guard should be explicit. | Add raw-event regression before public producer expansion. |
| L5 | Low | UUID not registered at edge can be accepted. | Deferred for compatibility with legacy edge feeds. Scanner skips unregistered PostgreSQL instruments. | Define registry enforcement rollout without breaking accepted raw V1 inputs. |
| L6 | Low | Frontend exclusive end omitted final second. | End date now maps to following UTC midnight. | Typecheck/build and isolated browser pass; specific last-second fixture remains to add. |
| L7 | Low | Scoped audit omitted job/agent/alert ownership joins. | Deferred. | Add scoped API regression before multi-factory use. |
| L8 | Low | Agreement pairs arbitrarily distant readings. | Deferred. | Define time-matching tolerance and fresh statistical validation. |
| L9 | Low | README claimed all `data/` ignored. | Corrected wording to distinguish tracked summaries and excluded raw data. | Documentation inspection. |
| L10 | Low | Two frozen Phase 6 files contain local paths; no license. | Privacy review written; no frozen edit, history rewrite or license applied. | Owner must approve sanitized publication lineage and license before public push. |

## Phase 7B.2 disposition update

The table above records the original Phase 7B review state. The following evidence supersedes its pending test notes without changing the historical results. Full methods, counts and limitations are in [PHASE7B2_REPORT.md](PHASE7B2_REPORT.md).

| Finding | Updated disposition | Measured evidence and limitation |
| --- | --- | --- |
| H1 | Locally resolved for tested boundaries | Actual PostgreSQL interruptions during active execution and result persistence recovered in 5.830/5.829 s with one persisted run each. Supervised child termination recovered after test-forced lease expiry. Production failover is untested. |
| M1 | Locally resolved for tested leases | Competing/stale owner was fenced; four forced lease losses ended with one failure audit and no open attempt. Exactly-once computation is not claimed. |
| M4 | Resolved in isolated recurrence test | Fail–pass–fail yielded one resolved and one open alert episode; different-metric pass did not resolve the failure; concurrent scan returned succeeded/busy. |
| M5 | Resolved in isolated material-identity replay | Additive versioned views admitted time-only recollection while preserving four genuine conflict groups from 14 physical attempts. The original Phase 7B scale fixture contains materially inconsistent repeated IDs and is preserved as historical benchmark evidence. |
| M8 | Resolved as an explicit operational scope guard | Gauge above 5,000 and agreement above 10,000 readings now return bounded-cohort outcomes; focused tests pass. |
| M9 | Partially resolved by withholding unsupported results | Cp/Cpk on a current cohort above 100 readings returns unsupported scope. Statistical long-window method remains unvalidated; no final-set tuning occurred. |
| L8 | Partially resolved by temporal guard | Pairs over one hour apart are excluded and counted. The tolerance needs real process validation. |

## Statistical evaluation consistency

Phase 3 accepted 46/50 (92%) **observable** persistent drift recall for `services.analysis.improved.investigate_v2`; overall drift recall in that work was 70/243 (28.8%). The seeded dashboard stores Phase 3 decisions from `scripts/seed_dashboard.py`, while its live investigation calls the Phase 4 worker rules. Those rules use reference residual EWMA/trend/shift/noise logic in `ToolGateway._statistical_drift`, then `deterministic()` combines calibration, matched parts, batch, operator and environment facts. Their baseline scale, thresholds, CUSUM use, peer gate and attribution rules differ from Phase 3. The Phase 4 frozen `tools.py` SHA-256 is `7dec9dc5…40d8dab`; the accepted audit blob is `7fd776717038421755be758a0c40c39f400ecaa55b8407ad819f20b8561e27f1`. Thus the historical 47.53% original and 41.36% remediation accuracy figures do not measure the exact current operational code. The new 41.36% below is a numerical coincidence on different cases.

The Phase 7B evaluation freeze was written before execution in `PHASE7B_EVALUATION_FREEZE.md`. Development smoke used seed 7103; final seeds 9203/9301/9409 were not tuned. The evaluator wrote measurements and calibration records to an isolated warehouse/database, persisted an inconclusive report, queued a job, ran the real job claim/execute path, and scored the **persisted report**. Its truth label remained only in the evaluator output; `load_snapshot`, `ToolGateway`, worker and model interface read no label, injected fault magnitude or restricted truth. This verifies the operational workflow rather than assuming isolated function equivalence.

| Fresh 162-case operational evaluation | Result |
| --- | ---: |
| Durable completions | 162/162 |
| Overall multiclass accuracy | 67/162 = 41.36% |
| Classified coverage / abstention | 64/162 = 39.51% / 98/162 = 60.49% |
| Accuracy conditional on classification | 49/64 = 76.56% |
| Incorrect classifications among classified cases | 15 |
| Instrument-drift recall overall | 6/18 = 33.33% |
| Prespecified observable drift-only recall | 4/4 = 100%; small favorable subset, **not** general recall |
| Additional favorable combined-fault cases | 2/2 correct; separate from the drift-only denominator |
| Clean-case root-cause false alerts | 0/18 |

Per-class precision/recall and the full confusion matrix are in `data/phase7b/operational_workflow_summary.json`; every case and failed attempt slot is in `operational_workflow_fresh.jsonl`. The root-cause engine still abstains frequently. Automatic **anomaly** reports have a separate clean-case alert rate of 2/18 (11.11%) in `anomaly_scan_score.json`; they must not be confused with the 0/18 root-cause false-attribution result. The scanner is an inconclusive review trigger and cannot authorize maintenance.

## Corrected ingestion-health benchmark

The original Phase 6 artifact and report are unchanged. `PHASE6_ERRATUM_2026-12-26.md` records that 12/12 ingestion-health calls at concurrency 16 after the original 1M run returned HTTP 200 with unavailable data. The new harness checks transport, JSON shape, application status and required data fields. It does not equate HTTP 200 with a usable result.

An isolated **direct warehouse load** inserted 1,723,565 attempts for 1,000,000 unique measurement IDs; 31,510 earlier isolated evaluation/Spark attempts were present. Direct loading tests query scale, **not Kafka/Spark ingestion throughput**. At measurement time, the isolated table held 1,755,075 attempts. Independent SQL reconciled 1,031,507 global canonical measurements, 1,000,000 in the default device-time window, 723,566 duplicate deliveries and 1 conflict against the API. The extra invalid Spark records explain why attempt count minus canonical count is not the physical duplicate count.

| Isolated same-stack run | Concurrency 1 | Concurrency 4 | Concurrency 16 |
| --- | ---: | ---: | ---: |
| Before default-window key fix, functional / HTTP | 60/60 / 60/60 | 60/60 / 60/60 | 60/60 / 60/60 |
| Before mixed-route p95 / throughput | 1,385.086 ms / 3.295 rps | 4,658.979 ms / 4.077 rps | 11,351.662 ms / 3.945 rps |
| After aligned-window fix, warm sequential run functional / HTTP | 60/60 / 60/60 | 60/60 / 60/60 | 60/60 / 60/60 |
| After warm mixed-route p95 / throughput | 77.756 ms / 13.956 rps | 56.205 ms / 131.810 rps | 138.905 ms / 182.639 rps |
| After fresh API process, concurrency 16 | — | — | **60/60 functional, p95 1,298.607 ms, 43.419 rps** |

The warm sequence reuses the 15-second cache and is **not** a cold-load comparison. The fresh-process concurrency-16 result is the more conservative after measurement. Ingestion-health calls within the 16-way run had median/p95 8,094.819/14,216.583 ms before the key fix and 1,168.957/1,363.390 ms after the cold restart. The same-stack cold 16-way mixed p95 fell 8.74× and throughput rose 11.0×. These are local synthetic measurements, not direct speedups over the original Phase 6 dataset. The frontend still has a 12-second timeout; the pre-fix run exceeded it, while the new isolated cold run did not. Resource sampling captured 14 before samples but only 1 after sample, so **peak CPU/memory reduction cannot be claimed**. The after sample recorded ClickHouse CPU 524.50% of one core; one sample does not estimate a peak.

The mixed-route median/p99 pairs in the same artifact order were: before, concurrency 1 **52.535/1,691.792 ms**, concurrency 4 **64.638/4,741.418 ms**, concurrency 16 **99.067/14,176.266 ms**; after aligned-window warm run, concurrency 1 **16.843/1,222.546 ms**, concurrency 4 **16.924/71.543 ms**, concurrency 16 **72.203/180.178 ms**; after fresh-process concurrency 16 **101.345/1,363.268 ms**. Per-request endpoint paths and latencies are retained in each JSON artifact. These small, mixed-route samples do not establish per-endpoint service-level objectives.

## Other validation and limits

- Real isolated Spark: numeric timestamp and broken JSON were quarantined, later valid record committed, checkpoint replay made no new attempts.
- Real isolated worker: idle PostgreSQL stop/start did not kill the process; queued job survived a second outage and yielded one persisted run. Active work and result-persistence outages remain untested.
- Real isolated calibration: a failed metric stayed failed despite another metric's pass, generated one alert, repeated scan was idempotent, and later pass on the same metric resolved it.
- Real isolated measurement-to-action: scanned report → API investigation → queued deterministic worker report and cited evidence → two proposal requests returning one task → unauthorized approval 403 → human approval → repeat approval 409.
- Local Ollama Qwen3 14B: three generic probes with `think:false` produced visible responses and `stop`; one isolated hybrid job accepted an annotation while retaining the deterministic `insufficient_evidence` cause, 2,240 input/143 output tokens and 3.995 s enqueue-to-durable completion. This is one development check, not a model reliability rate or accuracy gain.
- Python: **107 passed, 13 opt-in skipped**. Separately, the updated opt-in workflow integration passed (1); four isolated migration integration checks passed; all 10 PostgreSQL and four ClickHouse migrations reran. Frontend typecheck, lint, one component test and production build passed. One isolated Playwright browser test passed. A real GitHub Actions run has not occurred.
- `npm audit --offline --json` reported zero vulnerabilities among the locally known 316 frontend dependencies. Offline cache coverage is not a current registry vulnerability audit. The Python environment lacks `pip-audit`; Python dependency advisories were not independently checked in this phase.
- The original Phase 5 source archive still hashes to `b309ae16ac96a003aa56f31cbcd9bf716310868c4dbb9f20c7201fba690d1451`. Of 25 accepted Phase 3/4 evaluation files, 22 are in the canonical checkout and three excluded raw model result streams are present in the preserved backup; **25/25 hashes match**. Phase 6: 27 canonical and 12 preserved-backup artifacts, **39/39 hashes match**. No frozen artifact was edited.
- No source or result in this phase validates real manufacturing performance. The 1M direct load has a simplified distribution and does not prove ingestion throughput, query correctness for every factory/date scope, continuous Spark capacity or repeated load behavior. The Phase 7B operational evaluation uses fresh synthetic seeds but still shares the project's generator family.

## Publication privacy and reproducibility

All four accepted commits embed the personal author/committer email; four frozen Phase 6 JSON files and 15 documents embed local folder paths. Exact commit IDs, file names and the owner-approval publication strategy are in `PUBLICATION_PRIVACY_REVIEW.md`. GitHub's noreply setting affects future commits, not past Git objects. No frozen artifact or commit was rewritten. Apache-2.0 is a candidate for owner review because of its express patent grant; no license was applied. Do not publish this history as-is.

Reproduce in a **fresh isolated Compose project** with alternate localhost ports and credentials supplied through environment variables. Apply `scripts/migrate.ps1` or `scripts/migrate.sh` in order, then run `python -m scripts.check_phase7b_spark`, `python -m scripts.evaluate_operational_workflow`, `python scripts/summarize_phase7b_evaluation.py`, `python -m scripts.check_phase7b_worker_recovery`, `python -m scripts.check_phase7b_calibration`, `python -m scripts.check_phase7b_anomaly_workflow`, `python -m scripts.check_phase7b_hybrid`, and the guarded 1M API scripts. Each guarded script requires `OPTITRACE_PHASE7B_ISOLATED=1`; the evaluator additionally checks localhost test ports. The local test environment used the preserved backup's virtual-environment interpreter to execute canonical source; that backup source was not edited. Browser work used an isolated API/Vite pair. Artifact hashes for the eight tracked Phase 7B results can be regenerated with `Get-FileHash data/phase7b/* -Algorithm SHA256` (excluding ignored smoke and log files).

The accepted Phase 7B, 7B.2 and 7C work is recorded in one local milestone commit, `fix(reliability): resolve audit findings and validate operational analytics`. It was not pushed or published.

## Resume metric candidates, subject to owner review

- Reconciled 1,000,000 canonical synthetic measurements in an isolated ClickHouse query-scale test; 1,723,565 direct-load attempts, with API counts matching independently calculated canonical, duplicate and conflict totals. This was a **direct warehouse load**, not end-to-end ingestion throughput (`data/phase7b/api_1m_reconciliation.json`).
- Reduced same-stack, cold-process, 16-concurrent mixed-dashboard p95 from 11,351.662 to 1,298.607 ms while obtaining 60/60 functional responses in both runs. Workload distribution was synthetic and differs from Phase 6; before and after resource sampling was unequal (`api_1m_corrected.json`, `api_1m_cold16.json`).
- Completed 162/162 durable synthetic operational investigation jobs in a fresh held-out evaluation, with 41.36% root-cause accuracy and 60.49% abstention. This demonstrates execution and exposes limited attribution coverage, **not** an AI accuracy improvement (`operational_workflow_summary.json`).

## Phase 7C correction update (2026-12-26)

These entries supersede the tables above for the named findings.

| Finding | Correction |
| --- | --- |
| M13 | Exceeding 500 candidate cohorts aborts the whole scan. The demo dataset has 4,622. Scan outcomes are now recorded and shown, so an aborted scan differs from a clean one. Scalability is unchanged. |
| M18 | The instrument measurement, reference, statistics, capability and gauge endpoints returned 500 during a ClickHouse outage. They now return 503. Rejected queries and application bugs still return 500. |
| H4 | The harness also counted an overview with unavailable ingestion as functional. It now fails that response. No stored claim was affected. |
| M5 | The identity contract now has automated tests on [isolated infrastructure](ISOLATED_IDENTITY_TESTS.md). |
| L10 | Local paths occur in four Phase 6 files and 15 documents, not only two files. |
