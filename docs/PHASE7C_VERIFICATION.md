# Phase 7C: independent final verification

- **Date:** 2026-12-26 (UTC); updated the same day after the authorized corrections
- **Scope:** the Phase 7B and 7B.2 working tree on top of `5ad2df9`, uncommitted when verified, plus the final corrections
- **Status:** owner-accepted on 2026-12-26. Nothing was pushed or published, and Phase 8 was not started.

## Owner acceptance

On 2026-12-26 the owner accepted Phase 7B, Phase 7B.2 and Phase 7C, including the seven final corrections, for a synthetic, local-first engineering portfolio project, not commercial production deployment. Application development is frozen unless a confirmed release-blocking defect is found.

**Accepted decisions**

- Canonical measurement identity remediation.
- Worker recovery and lease fencing, within the tested fault scenarios.
- Independent verification.
- Scheduled anomaly screening, within its documented cohort and scheduling limits.
- API handling of dependency outages.
- Statistical and AI evaluation limitations.
- Reproducible isolated identity tests.
- Historical artifact integrity.

**Claims this project does not make**

- Exactly-once computation.
- Real manufacturing validation.
- Universal scanner coverage.
- Production-grade scalability.
- Independent accuracy improvement from the LLM.
- Operational attribution recall of 92%.

**Remaining limitations**

- Seven opt-in tests that depend on the demo environment were not rerun.
- No live LLM jobs were run in the final verification.
- Hosted GitHub Actions has not run.
- The browser, worker-fault and million-reading benchmark checks were not repeated after the final corrections.
- Publication privacy and licensing are still open.

Unfavorable evaluation results, historical benchmarks and documented limitations are preserved unchanged.

## 1. Final recommendation

**A. Ready for Phase 7B/7B.2 acceptance and Phase 8 release preparation.**

The original recommendation was **B**, subject to the four corrections below. All four are now made and tested, along with the benchmark and privacy corrections the owner added. I found no remaining material correctness, reliability or security defect.

This recommendation covers acceptance only. Publication still needs the privacy steps and a licence decision (section 11). The original verification was independent, but I also made these corrections, so the owner's review is their first independent check.

### Independent verification results

| Result | Conditions |
| --- | --- |
| **45 of 45** identity cases passed | Real normalizer, warehouse writer and migration 005, isolated |
| **40 of 40** jobs across 4 workers each ended with one persisted result | One worker and PostgreSQL killed; one abandoned lease expired by the test |
| **16** concurrent maintenance requests produced **1** task | Isolated API and PostgreSQL |
| End-to-end workflow completed without pre-seeded reports | Isolated; one favourable case, with the scan **triggered manually** |

Work may be computed more than once after a failure. Exactly-once computation is not claimed.

### Corrections made

| ID | Original finding | Why it mattered |
| --- | --- | --- |
| C1 | Automatic screening stops completely above 500 instrument/metric cohorts. Correct the behaviour or the description. | The report says the scanner "caps at 500 cohorts", which reads as partial coverage. It actually screens **none**. The accepted demo dataset has 4,622 candidate cohorts, so every scan of it would abort. |
| C2 | Return 503 when ClickHouse is down on the instrument endpoints, or correct the claim. | [ARCHITECTURE.md](ARCHITECTURE.md) line 7 and finding M18 say 503. Five endpoints I tested return 500 `internal_error`. |
| C3 | Update `tests/test_analysis_integration.py`. | This opt-in test still expects the old identity rule and now fails. |
| C4 | Give the new identity rule a repeatable regression check, and document how to run the isolated checks. | None of the 111 passing tests exercises migration 005. The scripts that do need two setup files that are neither in the repository nor described. |

| Item | Correction | Evidence |
| --- | --- | --- |
| C1 Scanner | Documents now say that more than 500 cohorts aborts the whole scan, and that the demo's 4,622 exceed it. Each scan records its outcome: `completed`, `completed_with_skips`, `aborted` or `failed`. The overview API and dashboard show the latest one. | Unit, frontend and real PostgreSQL tests; live worker run below |
| C2 Outages | The five instrument endpoints return 503 when ClickHouse is unreachable, times out or is overloaded. Rejected queries and application bugs still return 500. | 57 focused tests in [test_warehouse_outage.py](../tests/test_warehouse_outage.py); live shutdown below |
| C3 Old test | A hash-only difference is now expected to be canonical. The conflict case uses a changed value and is checked under both the old and new views. The test no longer writes to the demo warehouse. | Passed on a throwaway container |
| C4 Identity tests | Added [automated tests](../tests/test_material_identity_integration.py), the missing [setup files](../infra/isolated/compose.override.yaml) and [exact commands](ISOLATED_IDENTITY_TESTS.md). The first command set was added to CI. | 4 of 4 passed, including Kafka/Spark checkpoint replay |
| Benchmark harness | An overview with unavailable ingestion now counts as a failure. | Unit test; confirmed in the live run |
| Stored results | 204 stored overview responses inspected. No functional claim changes. | [Dated erratum note](PHASE6_ERRATUM_2026-12-26.md); based on response sizes because bodies were not stored |
| Privacy inventory | Lists all 4 commits, 4 Phase 6 data files and 15 documents. | [Inventory](PUBLICATION_PRIVACY_REVIEW.md) |

C1 adds one small table, in PostgreSQL migration 011, because the scanner runs in a separate process from the API. The scanner's cap, selection and statistics are unchanged.

To confirm that the identity tests can fail, I ran them against two deliberately broken copies of migration 005. Removing the measured value and adding collection time back were both detected.

### Automatic scan, separate from the manual one

The original end-to-end run called the scanner directly. After the corrections I ran a real worker on its own schedule against isolated databases:

| Step | Result |
| --- | --- |
| Worker's first scan after starting, no manual trigger | `completed`, 1 report created |
| Next scheduled scan about five minutes later, with 501 cohorts loaded | `aborted`, no new report; the overview showed the abort |
| ClickHouse container stopped (separate short run) | All five instrument endpoints changed from 200 to 503; the harness rejected the overview |

This shows that scheduled screening starts and repeats by itself. It covers two cycles with data loaded directly into ClickHouse. The full path from ingestion to human approval has only been run with a manual scan.

### Final validation

| Check | Result |
| --- | --- |
| Full Python suite | **170 passed**, 19 opt-in tests skipped by default |
| Opt-in tests also run in isolation | 12 passed: identity 4, scan outcome 2, canonical reader 1, migrations 4, workflow 1 |
| Opt-in tests not run | 7, unchanged from section 9 |
| All 11 PostgreSQL migrations applied twice | Passed |
| Frontend type check, lint, tests and build | Passed; 2 frontend tests |
| Documented Phase 7B setup commands | Followed in a scratch copy, under a different project name so existing containers were untouched. The identity replay again gave 14 attempts, 3 canonical and 4 conflicts. |
| Phase 3/4, Phase 6 and Phase 7B.2 hashes | 25/25, 39/39 and 9/9 match |
| Phase 5 source archive | Matches |
| Tracked data, integrity files, Phase 6 report and Phase 7A review | Unchanged from the last commit |

The browser test, worker-fault scripts and 1M benchmark were not repeated. The corrections do not change job recovery or warehouse queries.

**Known behaviour, left unchanged:** `/dashboard/ingestion` returns 503 for any ClickHouse error, including a rejected query. If ClickHouse rejects the API's credentials, the instrument endpoints return 500, because the warehouse is reachable but misconfigured. The new CI step has not run on GitHub.

---

**Sections 2 to 12 record the original verification, before the corrections.** Notes marked *Corrected* point to where a finding has since been resolved.

## 2. How this was verified

- All destructive tests ran in throwaway Docker projects on separate ports, using a scratch copy of the code. `services/` and `infra/` in that copy were byte-identical to the working tree. Only the Docker project name in the test scripts was changed.
- The demo environment received read-only queries only. The preserved backup was only read; its Python environment and frontend packages were used without writing to them.
- No frozen evaluation was rerun or tuned.
- The throwaway containers and volumes have been removed.

Labels used below:

- **Reproduced:** I ran it and saw the result.
- **Recomputed:** I recalculated the figure from stored records.
- **Inspected:** I read the code or evidence but did not run that path.

## 3. Priority findings

| Finding | Status | Evidence |
| --- | --- | --- |
| H1 Worker dies on database outage | **Verified** | Reproduced: idle, active and result-saving outages all recovered |
| H2 Malformed Kafka record blocks stream | **Verified** | Reproduced on real Kafka and Spark |
| H3 Ingestion health fails at 1M | **Verified** for the corrected fixture | Reproduced: 60/60 functional at concurrency 16 |
| H4 HTTP success counted as application success | **Verified**, with one small gap (section 5) | Recomputed: the Phase 6 run has 12/12 unavailable ingestion responses. The erratum is accurate. |
| M1 Lease loss exhausts attempts | **Verified** | Reproduced |
| M2, M3, M4 Calibration status, alert and recurrence | **Verified** | Reproduced: fail, pass, fail gives one resolved and one new open alert |
| M5 Recollection removes valid measurements | **Verified**; automated coverage missing (C4). *Corrected.* | Reproduced: 45/45 identity cases |
| M6 Alias reassignment | **Verified** | Reproduced: reassignment rejected |
| M7 Extra CSV column | **Verified** | Unit test executed |
| M8, M9, L8 Statistical scope limits | **Verified as limits**, not as validated methods | Inspected; unit tests executed |
| M10 Capability without new readings | **Verified** | Unit test executed |
| M11 Duplicate maintenance tasks | **Verified** | Reproduced: 16 simultaneous requests produced one task |
| M12 Model-chosen cause saved as a report | **Verified** | Inspected; unit test executed |
| M13 No automatic anomaly reports | **Partly verified** (C1). *Corrected: abort is now recorded and shown.* | Reproduced working below 500 cohorts and aborting above |
| M14 92% credited to the wrong method | **Verified** | Inspected and recomputed |
| M15 Stream rate setting | **Correctly left as a limitation** | Inspected |
| M16 Ollama benchmark configuration | **Not independently run** | Inspected only |
| M17 CI collection failure | **Locally verified** | Equivalent local checks pass; no GitHub Actions run exists |
| M18 API failures indistinguishable | **Partly verified** (C2). *Corrected.* | Reproduced |

## 4. Measurement identity

**Result: the new identity rule is correct for every case tested.**

The project's own replay ([script](../scripts/check_phase7b2_identity.py)) gave the reported result on real Kafka, Spark and ClickHouse: 14 attempts, 12 valid, 2 quarantined, 3 canonical and 4 conflicts. Replaying from the checkpoint added no attempts.

I also wrote an independent matrix using the real normaliser, warehouse writer and [migration 005](../infra/clickhouse/migrations/005_material_identity.sql). All 45 asserted cases passed:

| Property | Result |
| --- | --- |
| Only the collection time differs | One canonical measurement. The old v1 view returned none. |
| Same event delivered five times | One canonical, five raw attempts kept |
| Any of 15 stored columns changed or, where it had a value, set to null | Conflict every time |
| Any of six fields held only in the raw payload changed | Conflict every time |
| Reading, lot, temperature, operator, recipe or product changed at source | Conflict every time |
| Recollection followed by a real change | Conflict, all three attempts kept |
| Only the schema version differs | One canonical |
| Two instruments with otherwise identical source data | Different measurement IDs |

On the demo ledger, a read-only comparison found 1,523,128 IDs canonical under both the old and new rules, and none newly excluded. Six IDs are newly admitted. All six are Phase 3 test rows with identical content.

**Do the regression tests establish this? No.** The 111 tests cover the normaliser and collector, but none queries the new views. CI migration tests cover only the v1 views. The one integration test that touches the new view fails: its "conflict" rows differ only in hash letters, so the new rule correctly treats them as the same measurement. The test is out of date, not the rule. *Corrected (C3, C4).*

Behaviours to know about, neither blocking:

- If the first delivery is rejected (for example, a wrong Kafka key) and a later delivery is valid, the measurement stays a visible conflict. This is the documented conservative design.
- The view assumes raw payloads are base64. The demo has 421,174 older rows stored as plain text, for which raw-only field changes would not be detected. Those rows do not carry the affected fields, so there is no current effect.

## 5. Ingestion and API

**Quarantine and replay.** Malformed records were quarantined, later valid records were stored, and checkpoint replay was stable.

**Corrected 1M fixture.** I regenerated and reconciled it: 1,723,565 attempts, 1,000,000 canonical, 723,565 duplicates, 0 conflicts, 0 invalid. Ingestion-health counts matched.

**Benchmarks.** Every stored p50, p95 and p99 was recomputed and matches.

| Fresh API process, concurrency 16 | Functional | p95 | Requests/s |
| --- | --- | --- | --- |
| Phase 7B.2 stored result | 60/60 | 1,315.5 ms | 42.98 |
| My run | 60/60 | 1,993.5 ms | 28.00 |

My run shared the machine with other tests, so it confirms function, not speed. Quote the stored latency only as one local measurement.

The documents correctly say that the Phase 6 and 7B workloads are not equivalent, and that warm-cache results are not cold capacity. "Cold" here means a fresh API process; ClickHouse itself was not restarted.

**Failure reporting (C2).** With ClickHouse unreachable, and separately with its credentials rejected:

| Endpoint | Response |
| --- | --- |
| `/dashboard/ingestion` | 503, correct |
| `/dashboard/overview` | 200 with ingestion marked `unavailable` |
| Instrument measurements, references, statistics, capability, gauge | **500 `internal_error`** |

The handler in `services/api/app.py:105` does not recognise the error type raised by the ClickHouse client. The failure is visible and logged, but mislabelled as an application bug. *Corrected for unavailability; rejected credentials still give 500.*

**Benchmark check gap.** The harness counts an overview response as functional even when its ingestion section is unavailable (`scripts/benchmark_api_model.py:45`). Stored results do not appear affected: every overview response is the same size, and the ingestion calls in the same runs succeeded. *Corrected.*

## 6. Worker recovery

| Scenario | Result | Basis |
| --- | --- | --- |
| Database outage while idle | Recovered in 9.8 s | Reproduced |
| Queued job after restart | Completed in 6.1 s, 1 run | Reproduced |
| Outage during an active investigation | Recovered in 6.1 s, 1 run | Reproduced |
| Outage while saving the result | Recovered in 6.1 s, 1 run | Reproduced |
| Worker process killed under supervisor | Restarted, 2 attempts, 1 run | Reproduced; lease expiry forced |
| Stale worker tries to save | Rejected | Reproduced |
| Commit succeeds but the reply is lost | 1 run | Reproduced by simulation |
| Repeated lease loss | Job failed cleanly with 1 audit record | Reproduced; lease expiry forced |
| 4 workers, 40 jobs, one worker killed and PostgreSQL killed | 40/40 succeeded, exactly 1 run each | Reproduced; one abandoned lease expired by the test |
| 16 simultaneous maintenance proposals | 1 task | Reproduced |
| 10 simultaneous approvals | 1 accepted, 9 rejected, 1 audit record | Reproduced |

**Not tested, theoretical only:** waiting out the real 15-minute lease, PostgreSQL failover, disk loss, network partitions and long outages. Work may be computed more than once; only one result is saved.

I found no remaining release-blocking recovery defect.

## 7. Statistical and AI claims

Recomputed from the stored 162 cases:

| Measure | Value |
| --- | --- |
| Jobs completed | 162/162 |
| Exact-label accuracy | 67/162 (41.4%) |
| of which correct classifications | 49 |
| of which correct abstentions | 18 |
| Correct when a cause was given | 49/64 (76.6%) |
| Abstained | 98/162 (60.5%) |
| Fault cases correctly identified | 41/126 (32.5%) |
| Observable instrument drift | 4/4 |
| Observable combined faults | 2/2, reported separately |

- **92% figure:** correctly confined to the Phase 3 experimental method. No document credits it to the operational workflow.
- **Observable-case discrepancy:** corrected.
- **Four methods kept distinct:** Phase 3 experiment, historical Phase 4 evaluation, current operational attribution and automatic screening.
- **Unsupported statistics:** withheld with an explicit status.
- **Forecasting:** labelled experimental and read-only. Its missed crossings and abstentions are stated in the README.
- **Change-point detector:** absent from the API, agent and dashboard.
- **LLM:** no accuracy gain is claimed. The deterministic cause cannot be overridden through the operational API.

## 8. Functional workflow

**Result: the full workflow ran once, continuously, without a pre-made report or label.**

1. I created 60 production and 60 reference readings for a new instrument, with a step change of 0.8 in the last 20 of each.
2. They went through the edge collector, Kafka and Spark, together with a full recollection and one malformed message.
3. The warehouse held 241 attempts, 1 quarantined and 120 canonical. The old v1 view would have returned 0.
4. The scanner created one `inconclusive` report. A second scan created none.
5. A real worker process investigated and reported `instrument_bias`, supported by the reference readings and calibration status. That fits the injected fault.
6. Two proposals produced one task. An investigator could not approve it (403), a separate maintainer could (200), and a repeat was rejected (409).

Two parts were not automatic: I called the scanner directly instead of waiting for its schedule, and inserted the instrument and calibration records directly. This is one favourable case, not accuracy evidence.

**Scanner limits (C1):**

- With 540 cohorts the scan raised `anomaly candidate cap exceeded; scan incomplete` and produced nothing, although 300 cohorts were eligible (`services/api/anomaly_scan.py:30`). The only trace is a worker log entry.
- A unit test confirms this abort is deliberate, so the design is defensible. The description is what misleads.
- On the 1M fixture all 240 cohorts were skipped as too large, and the scan took 90.5 s. The scan runs inside the worker loop, so that worker processes no queued jobs meanwhile.

The dashboard does say that screening is experimental and that no report does not establish instrument health. It does not say when a scan was abandoned. *Corrected.*

## 9. Tests and integrity

| Check | Result |
| --- | --- |
| Full Python suite | **111 passed**, 13 skipped |
| Migration integration tests | 4 passed |
| Workflow integration test | 1 passed |
| Warehouse analysis integration test | **1 failed** (C3). *Corrected: now passes.* |
| All 10 PostgreSQL and 5 ClickHouse migrations, applied twice | Passed |
| Frontend type check, lint, unit test and build | Passed; there is only one frontend unit test |
| Isolated browser test | 1 passed |
| Phase 7B.2 manifest | 9/9 match |
| Phase 3/4 hashes | 25/25 match |
| Phase 5 source archive | Matches |
| Phase 5B hashes | All match |
| Phase 6 hashes | 39/39 match |

Some large Phase 3/4 and Phase 6 files exist only in the backup and were checked there. Phase 7B artifacts have no manifest. The 7B.2 manifest omits two scripts: `check_phase7b2_reconciliation.py` and `benchmark_phase7b2_api.py`.

### Not independently executed

- Seven opt-in tests, one in each of these files: `test_dashboard_integration`, `test_phase2_integration`, `test_phase5b_migration_integration`, `test_phase5b_reconciliation_integration`, `test_phase5b_stream_integration`, `test_reference_integration` and `test_scheduler_integration`. They expect the demo stack or its seeded data.
- The project's own anomaly-workflow script. My continuous run covered the same path.
- Any live LLM or hybrid job, including the Ollama measurements.
- The frozen 162-case evaluation and scanner evaluation. I recomputed the former from its records; the scanner's 69/126, 2/18 and 15/18 figures were reviewed only.
- Phase 7B.2 warm-cache runs and concurrency levels 1 and 4. Stored records were recomputed.
- GitHub Actions, which cannot run before publication.

## 10. Source inspected

| Area | Files |
| --- | --- |
| Identity | [005_material_identity.sql](../infra/clickhouse/migrations/005_material_identity.sql), [normalize.py](../services/stream/normalize.py), [job.py](../services/stream/job.py), [collector.py](../services/edge/collector.py) |
| Worker | [jobs.py](../services/api/jobs.py) (`claim` line 152, `complete` line 187), [supervise_worker.py](../scripts/supervise_worker.py) |
| Screening and calibration | [anomaly_scan.py](../services/api/anomaly_scan.py), [scheduler.py](../services/api/scheduler.py), [calibration.py](../services/api/calibration.py) |
| API | [app.py](../services/api/app.py), [dashboard.py](../services/api/dashboard.py), [repository.py](../services/api/repository.py) |
| Attribution | [tools.py](../services/agent/tools.py), [hybrid.py](../services/agent/hybrid.py) |
| Other | PostgreSQL migrations 007–010, [App.tsx](../web/src/App.tsx), benchmark and check scripts, CI workflow, Phase 7 documents |

## 11. Release readiness

**Confirmed blockers for accepting Phase 7B/7B.2:** none. The minor corrections C1–C4 have been made.

**Must be handled before anything is made public:**

- All four commits contain a personal email address. Do not publish the current history.
- Local folder paths appear in **four** Phase 6 data files, not two. At the time, the privacy review named only the two warehouse comparisons; the others are `kafka_outage_recovery.json` and `spark_offsets_10000_100k.json`. Paths also appear in 15 tracked or new documents, including the README, AGENTS.md and the Phase 7B.2 report. *The inventory now lists them all.*
- The licence is undecided.

The privacy plan is sound: keep this repository private and publish a separate, reviewed copy. A pattern search found no API keys or private keys, and no Windows user-folder path. It is not a substitute for a dedicated secret scan before publication.

**Acceptable, documented limitations:**

- no real manufacturing data or validation
- limited classification coverage and frequent abstention
- experimental screening and forecasting
- no demonstrated accuracy gain from the LLM
- no sustained production throughput claim
- no multi-tenant deployment

**Also non-blocking:**

- A new calibration failure can take up to a day to raise an alert, because the check runs once per UTC day.
- The demo database does not yet have the new migrations.
- The worker fault script works only on Windows.

## 12. Defensible resume metrics

Each needs its qualifier:

1. Reconciled **1,000,000 of 1,000,000** unique synthetic measurements from 1.72M delivery attempts, with no conflicts. *This was a direct database load, not streaming throughput.*
2. **40 of 40** queued investigations each ended with one saved result across 4 workers, despite a killed worker and a killed database. *Local fault test; one abandoned lease was expired by the test.*
3. Recovered from PostgreSQL interruptions during active work in about **6 seconds** with no duplicate result. *Local and isolated.*
4. **60 of 60** API requests functionally correct at concurrency 16 on the 1M dataset. *If quoting the 1.3 s p95, call it one local run after an API restart.*
5. **45 of 45** identity cases separated harmless recollection from real data changes. *The repository now contains an equivalent automated test, with slightly different cases.*
6. **170** automated Python tests passing, plus 12 opt-in tests on isolated infrastructure.

Do not claim 92% accuracy for the operational workflow, production throughput, real factory use, or an accuracy gain from the LLM. If accuracy is mentioned, give 41.4% overall with 60.5% abstention, not 76.6% alone.
