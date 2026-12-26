# Phase 7A independent engineering review

**Status:** Accepted by the project owner on 25 December 2026. Acceptance covers the audit findings, evidence, limitations and recommendations. It does not authorize any fix. No application code, schema, configuration or frozen artifact was changed. Phase 7B has not started and needs separate authorization.

**Reviewed:** canonical checkout at commit `0fcc1bb`, 25 December 2026. All data is synthetic. Nothing here describes real manufacturing performance.

## 1. Summary

The core data design is sound. The attempt ledger, exact canonical views, fenced job completion and human approval gate all held up. The main weaknesses are in failure handling, and one published Phase 6 result is wrong.

| ID | Severity | Finding |
| --- | --- | --- |
| H1 | High | The worker exits on any PostgreSQL outage and strands its running job |
| H2 | High | One malformed Kafka record permanently stops ingestion |
| H3 | High | Ingestion health returned no data for every request at concurrency 16 |
| H4 | High | Phase 6 reports those 12 failures as successes |
| M1 | Medium | Two worker losses permanently fail a job and leave its records inconsistent |
| M2 | Medium | A later pass on another metric hides a failed calibration |
| M3 | Medium | A failed calibration raises no alert |
| M4 | Medium | A recurring calibration alert is never raised again |
| M5 | Medium | Re-collecting a source file after losing the edge database removes valid measurements |
| M6 | Medium | Correcting a station alias and replaying creates a second measurement |
| M7 | Medium | One CSV row with an extra column blocks every later row in the file |
| M8 | Medium | The statistics view silently drops the newest readings |
| M9 | Medium | Cp/Cpk becomes unavailable for stable processes as the window grows |
| M10 | Medium | Cp/Cpk is reported with no readings after the baseline |
| M11 | Medium | Repeated clicks create duplicate maintenance tasks |
| M12 | Medium | The API can save a model-chosen cause as an investigation report |
| M13 | Medium | No service creates anomaly reports from ingested data |
| M14 | Medium | The 92% figure describes a method the worker does not run |
| M15 | Medium | The continuous stream is capped at about 200 events/s |
| M16 | Medium | The Ollama benchmark measured hidden reasoning, not the application's setup |
| M17 | Medium | CI fails at test collection |
| M18 | Medium | API failures are neither logged nor distinguishable |
| L1–L10 | Low | See section 5 |

No finding was rated Critical. This is a single-user local system on synthetic data.

### Priority release findings

The owner flagged these at acceptance. Both affect published claims, so resolve them before any public release. Their severity ratings are unchanged.

| Finding | Discrepancy | Needed before release |
| --- | --- | --- |
| H4 | **HTTP success is not application success.** Phase 6 reports 0/60 errors at concurrency 16, but 12 of those 60 responses carried no data | A dated erratum, a benchmark that checks response content, and a visible degraded status (M18) |
| M14 | **The evaluated drift algorithm is not the operational one.** The 92% result (46 of 50 observable cases) belongs to a method the worker does not run | The method named beside every figure, and no claim that 92% describes operational investigations |

### Carried forward to Phase 7B

These confirmed findings stay open for Phase 7B, once authorized:

- **Calibration:** M2 (a pass on another metric hides a failure), M3 (no alert for a failed calibration) and M4 (recurring alerts suppressed).
- **Automatic anomaly generation:** M13 (no service creates anomaly reports from ingested data).

### Evidence labels

- **Reproduced:** I ran the code and saw the failure.
- **Confirmed by inspection:** the code or stored evidence is unambiguous, but I did not run that path.
- **Risk:** plausible but not demonstrated. These are listed separately in section 6.

## 2. Method and limits

- Python code was imported from the canonical checkout using the backup's interpreter, with bytecode writing disabled.
- Worker tests used a throwaway PostgreSQL 17.6 container with all six migrations. Stream tests used a throwaway Kafka broker and the project's Spark image. Both were removed afterwards.
- The running `optitrace` ClickHouse received read-only queries only.
- Local Ollama received the three generic Phase 6 prompts. No frozen incident was used and nothing was tuned.

| Check | Result |
| --- | --- |
| Default Python suite | 96 passed, 13 opt-in skips |
| Frontend type check, lint, unit test, build (scratch copy) | Passed (1 unit test) |
| Opt-in integration tests | **Not run.** They write to, or stop, the shared live stack |
| Playwright tests | **Not run.** They need a configured token and write to the live database |
| Live HTTP API | **Not run.** The canonical checkout has no `.env` |
| 100K and 1M ingestion, Spark cap comparison | **Not repeated.** Assessed from stored artifacts |

Timings come from one shared host and are descriptive.

## 3. High-severity findings

### H1. The worker exits on any PostgreSQL outage and strands its running job

- **Evidence level:** Reproduced.
- **References:** `services/api/jobs.py:220`, `services/api/jobs.py:196-199`, `services/api/jobs.py:131`, `scripts/start_dashboard.ps1:39`
- **Description:** `claim()` is called outside any exception handler. If the database is also down when a job finishes, `complete()` raises, the handler calls `fail()`, and `fail()` opens another connection that raises too. Nothing restarts the process. It is launched hidden, with no log file.

| Scenario | Result |
| --- | --- |
| Idle worker, database stopped | Exit code 1 |
| Database stopped while a job ran | Exit code 1 after 7.6 s; job left `running` with 891 s of lease remaining |
| Worker killed mid-job, new worker started | New worker ignored the job until its 15-minute lease expired |
| Lease expired (set manually) | Job reclaimed; attempt 1 recorded as `lease_expired`/`worker_lost`; attempt 2 succeeded with exactly one run |
| Old owner tried to complete after losing its lease | Rejected with `job lease lost` |

- **Reproduce:** Start a worker against an isolated database with a job whose snapshot load is slowed to 4 s. Stop PostgreSQL during the job. Check the exit code, restart PostgreSQL and read the job row.
- **Impact:** Investigations stop until someone notices and restarts the worker. An interrupted job then waits up to 15 minutes. No job was lost or duplicated in these tests.
- **Correction:** See section 7.
- **Regression test:** Stop and restart PostgreSQL around an idle worker and a busy worker. Assert that the same process survives, the job succeeds and exactly one run exists.

### H2. One malformed Kafka record permanently stops ingestion

- **Evidence level:** Reproduced with the real Spark job.
- **References:** `services/stream/normalize.py:26`, `services/stream/normalize.py:28`, `services/stream/normalize.py:62`, `services/stream/normalize.py:107`, `services/stream/normalize.py:131`, `services/stream/normalize.py:147`, `services/stream/normalize.py:159`, `services/stream/normalize.py:244`, `services/stream/job.py:47-49`, `compose.yaml:75-103`
- **Description:** `normalize()` promises never to drop an offset, but several malformed inputs raise exceptions it does not catch. The exception fails the whole microbatch.

| Input | Exception |
| --- | --- |
| `device_time` is a number or list | `AttributeError` |
| `device_time` is `0001-01-01T00:00:00+14:00` | `OverflowError` |
| `metric_code` or `schema_version` is a list | `TypeError` |
| `source_record` is a string or null | `AttributeError` |
| JSON nested 8,000 levels deep | `RecursionError` |
| Integer with 5,000 digits | `ValueError` |
| Text containing a lone surrogate, such as `"\ud800"` | `UnicodeEncodeError` when the row is written |

I published `{"schema_version":1,"device_time":1767225600}` and one ordinary invalid record to an isolated topic. Spark exited with code 1 at `services/stream/normalize.py:26`. A restart with the same checkpoint failed identically. The checkpoint held a planned offset range and no commits.

- **Reproduce:** Call `normalize()` with each input above. For the full stream, publish the record shown to an isolated topic, run the Spark job once, then run it again with the same checkpoint.
- **Impact:** Every partition stops, not only the affected one. Restarting does not help. Raw data is retained for 7 days, so a longer stall can lose data. The project's own edge collector validates its input and is unlikely to send these records; any other producer, or a collector bug, could.
- **Correction:** Wrap normalization of each record. On any unexpected exception, write an invalid attempt with the original bytes and a reason such as `normalizer_error`. Also handle null Kafka values and headers, and sanitize text that cannot be encoded. Sink errors must still fail the batch.
- **Regression test:** Run every input above through `normalize()` and the ClickHouse row encoder. Assert one invalid attempt each. Add a stream test that mixes a bad record with valid ones.

### H3. Ingestion health returned no data for every request at concurrency 16

- **Evidence level:** Confirmed from stored artifacts and the ClickHouse query log. Query costs were measured.
- **References:** `services/api/dashboard.py:462-495`, `services/api/dashboard.py:64-74`, `services/api/dashboard.py:500-505`, `web/src/api.ts:21`
- **Description:** Each request runs five ClickHouse queries in sequence. Two of them group the entire attempt table by measurement ID, whatever time window was requested. The query plan reads all 318 of 318 granules.

After the 1M load, at concurrency 16:

- All 12 ingestion responses were 534 bytes. Successful ones were 1,247 bytes. The "warehouse unavailable" response is exactly 534 bytes.
- ClickHouse logged exactly 12 `TIMEOUT_EXCEEDED` errors at 23:01 UTC, all on the metadata-completeness query, at its 8-second limit.

The browser also gives up after 12 seconds. Eleven of those 12 requests took longer than that.

**Measured query cost** (1,723,565 attempts, 30-day window). Every rewrite returned the same values as the original.

| Query | Alone | 12 concurrent |
| --- | ---: | ---: |
| Metadata completeness, current | 0.45–0.57 s, about 2.3 GiB memory | Failed: memory limit exceeded |
| Metadata completeness, candidate IDs first | 0.014–0.023 s | 112 queries/s |
| Conflict count, current | 0.28–0.80 s | 0.8 queries/s |
| Conflict count, repeated IDs first | 0.14–0.17 s | 8.1 queries/s |
| Attempt summary | 0.14–0.22 s | 10.3 queries/s |

My concurrency test had no 8-second limit, so its failure was a memory error rather than a timeout.

- **Limit of this evidence:** The metadata rewrite helps because few measurements fall in the 30-day window. Over a window covering 1.17 million measurements it gave no improvement (0.46–0.49 s against 0.43–0.46 s).
- **Reproduce:** In the stored concurrency artifact, compare the `bytes` of ingestion responses at each level. In ClickHouse, run `EXPLAIN indexes = 1` on the metadata query, and read `system.query_log` for the 23:01 UTC timeouts.
- **Impact:** The health page goes blank under load, when it is most needed.
- **Correction, in order:**
  1. Restrict the canonical query to IDs with any attempt in the window, then aggregate **all** attempts for those IDs. This keeps duplicate, conflict, quarantine and late-arrival handling unchanged.
  2. Count conflicts only among IDs with more than one attempt.
  3. Add a short cache of 15–30 s in which identical concurrent requests share one result. Show the snapshot time.
  4. Re-measure. Wide windows still need this cache or further work.
- **Not recommended yet:** I found no evidence that new indexes or connection pooling would help. A new local connection costs about 1.5 ms. Materialized views and counters are riskier, because a late conflicting attempt must remove a measurement that was already counted.
- **Regression test:** On a fixture with duplicates, conflicts, invalid rows and late arrivals, assert that old and new queries return identical results, including a conflict whose second attempt lies outside the window. Add a concurrency test that checks response content.

### H4. Phase 6 reports those 12 failures as successes

- **Evidence level:** Confirmed from stored artifacts.
- **References:** `scripts/benchmark_api_model.py:50-63`, `docs/PHASE6_REPORT.md:155`, `docs/PHASE6_REPORT.md:164`, `docs/PHASE6_REPORT.md:166`, `data/phase6/api_concurrency_after_1m.json`
- **Description:** The benchmark counts only HTTP status. The endpoint returns 200 even when it has no data. The report therefore states "0/60" errors and "zero errors in this small request sample".
- **Impact:** The 14.665 s ingestion-health mean describes only requests that failed inside the server. The level's 15.895 s p95 and 3.626 req/s also include them. The accurate statement is that **12 of 12 ingestion-health requests failed to return data at concurrency 16**. Results at concurrency 1 and 4 are not affected.
- **Reproduce:** Group the ingestion observations in the artifact by `bytes`. Compare with the size of the endpoint's unavailable response.
- **Correction:** Add a dated erratum to the Phase 6 report. Keep the original artifact unchanged. Make the benchmark check response content.
- **Regression test:** Give the benchmark a stub that returns 200 with `status: unavailable`, and assert that it counts a failure.

## 4. Medium-severity findings

### M1. Two worker losses permanently fail a job and leave its records inconsistent

- **Evidence level:** Reproduced.
- **References:** `services/api/jobs.py:122-124`, `services/api/jobs.py:129`, `infra/postgres/migrations/005_dashboard_jobs.sql:11`
- **Description:** An attempt is consumed when a job is claimed, and the limit is two. Two infrastructure interruptions therefore exhaust a job that never had a fault of its own. The exhausted job keeps its lease owner, its second attempt stays open, and no audit record is written. That `claim()` call also returns nothing even when another job is waiting.
- **Reproduce:** Kill the worker during attempts 1 and 2, expiring the lease each time, then call `claim()` with a second job queued.
- **Impact:** A valid investigation fails for infrastructure reasons, with misleading history. The waiting job is only delayed by one poll.
- **Correction:** Count lost leases separately, with their own limit. Close the attempt, clear the lease and write an audit record. Continue to the next job.
- **Regression test:** Repeat the steps above and assert clean final records and an immediate claim of the waiting job.

### M2. A later pass on another metric hides a failed calibration

- **Evidence level:** Reproduced.
- **References:** `services/api/calibration.py:14-21`, `services/api/repository.py:259-266`, `services/agent/tools.py:194-199`
- **Description:** Certification uses the latest signed calibration for any metric. With optical transmission failed 10 days ago and haze passed 5 days ago, the function returns `certified`. The agent's version filters certificates by metric but still takes the latest calibration of any metric, so it can make the opposite mistake.
- **Reproduce:** Call `certification_status()` with those two calibrations.
- **Impact:** An instrument can appear certified for a metric it failed. The seeded demo uses one metric per instrument, so it does not show this.
- **Correction:** Evaluate certification per instrument **and** metric, using one shared function.
- **Regression test:** Cover fail/pass and pass/fail across two metrics in the API, scheduler and agent.

### M3. A failed calibration raises no alert

- **Evidence level:** Reproduced.
- **References:** `services/api/scheduler.py:36-55`
- **Description:** Alerts depend on certificate dates and recent reference readings. The scheduler computes certification status but never acts on a failed result. A failed calibration with a valid certificate and a fresh reading produced an empty alert list.
- **Reproduce:** Call `collect_alerts()` with that row.
- **Impact:** The most direct sign of a bad instrument produces no alert.
- **Correction:** Add a `failed_calibration` alert kind. This needs an additive change to the database check constraint.
- **Regression test:** Assert that alert for a failed latest calibration.

### M4. A recurring calibration alert is never raised again

- **Evidence level:** Reproduced.
- **References:** `services/api/scheduler.py:18-19`, `services/api/scheduler.py:112-116`, `infra/postgres/migrations/006_quality_operations.sql:42`
- **Description:** The fingerprint contains only kind, instrument and source, and is unique forever. Verification was missing on day 0, received on day 1 and missing again on day 60. Only the first alert was created.
- **Reproduce:** Call `run_daily()` for those three days on an isolated database.
- **Impact:** Later occurrences are silent.
- **Correction:** Track open and resolved episodes, and include the episode in the fingerprint.
- **Regression test:** Assert two alerts for that sequence, and one alert for repeated scans within an episode.

### M5. Re-collecting a source file after losing the edge database removes valid measurements

- **Evidence level:** Reproduced for the hashes. Removal is confirmed by the canonical view definition.
- **References:** `services/stream/normalize.py:42-47`, `services/stream/normalize.py:56`, `infra/clickhouse/migrations/003_analysis_context.sql`
- **Description:** Both hashes include `collector_time`. Collecting the same source row five minutes later gave the same measurement ID, two valid attempts and two different hashes. The canonical view treats that as a conflict and excludes the measurement.
- **Reproduce:** Adapt one record with two collector times and normalize both.
- **Impact:** Rebuilding a lost edge database and replaying its files silently removes good measurements from analysis.
- **Correction:** Exclude `collector_time` from the hash that decides conflicts, under a new validation version. Until then, document that files must not be re-collected without the original outbox.
- **Regression test:** Assert one canonical row for two collections, and still a conflict when the reading differs.

### M6. Correcting a station alias and replaying creates a second measurement

- **Evidence level:** Reproduced.
- **References:** `services/edge/vendors.py:136-141`, `services/edge/identity.py`
- **Description:** Measurement identity includes the resolved instrument. After an alias was reassigned to another instrument, replaying the same source row was accepted as new. The outbox then held two events for one physical reading.
- **Reproduce:** Register an alias, ingest a row, resolve a conflicting registration to a second instrument and ingest the row again.
- **Impact:** One reading counts for two instruments.
- **Correction:** Detect an already-ingested source hash that maps to a different instrument, and quarantine it for explicit correction.
- **Regression test:** Assert that the replay is quarantined.

### M7. One CSV row with an extra column blocks every later row in the file

- **Evidence level:** Reproduced.
- **References:** `services/edge/collector.py:121-126`, `services/edge/collector.py:143-153`
- **Description:** Extra columns receive a `None` key, which cannot be sorted for hashing. The error occurs in the file reader, outside the per-row handler. With three rows and an extra value on the second, one row was stored, none was quarantined and the third was never read.
- **Reproduce:** Ingest that three-row file.
- **Impact:** The rest of the file is not collected until someone repairs it. The command does fail visibly.
- **Correction:** Detect extra columns and quarantine that row with its raw contents.
- **Regression test:** Assert two accepted rows and one quarantined row.

### M8. The statistics view silently drops the newest readings

- **Evidence level:** Confirmed by inspection and a read-only query.
- **References:** `services/api/dashboard.py:289`, `services/api/dashboard.py:417`, `services/api/dashboard.py:439`
- **Description:** The query sorts oldest first and stops at 1,000 rows, without a warning. In the 1M dataset, one 30-day series had 1,701 readings. The first 1,000 end on 15 January; the data runs to 30 January. In that dataset, 720 of 960 instrument, metric and 30-day groups exceed 1,000 rows. Gauge and agreement have the same pattern at 5,000 and 10,000 rows.
- **Reproduce:** Count one series over 30 days and compare its last timestamp with that of the first 1,000 rows.
- **Impact:** Recent drift can be absent from the control chart while the page looks complete. The seeded demo has at most 76 readings per series, so it does not show this.
- **Correction:** Request one extra row and report truncation, as the capability endpoint already does. Select the newest rows, or return an explicit refusal.
- **Regression test:** With 1,001 readings, assert that the newest is present or that truncation is stated.

### M9. Cp/Cpk becomes unavailable for stable processes as the window grows

- **Evidence level:** Reproduced by simulation (600 runs per size, 40-reading baseline, no process change).
- **References:** `services/analysis/capability.py:57-72`

| Readings | Withheld as "unstable" |
| ---: | ---: |
| 30 | 42.2% |
| 100 | 77.2% |
| 300 | 95.8% |
| 1,000 | 100% |

- **Description:** Any single control signal withholds the result. Several rules are checked on every reading, so false alarms accumulate. The limits are also estimated from a small baseline.
- **Reproduce:** Draw baseline and study readings from the same normal distribution and call `capability()`.
- **Impact:** This errs on the safe side, but the "unstable" label is usually wrong for long windows.
- **Correction:** Define a stability rule with a stated false-alarm rate for the window length. Validate it on new development seeds, not on frozen data.
- **Regression test:** Assert a bounded false-unstable rate and continued detection of real shifts.

### M10. Cp/Cpk is reported with no readings after the baseline

- **Evidence level:** Reproduced.
- **References:** `services/analysis/capability.py:46-49`, `services/api/dashboard.py:369-374`
- **Description:** The message requires 8 readings after the baseline, but the code checks the total count. Thirty baseline-only readings returned `available` with Cp 3.06 and Cpk 2.97.
- **Reproduce:** Call `capability(b, b, lower=0, upper=20)` with 30 readings.
- **Impact:** The baseline is used to judge its own stability.
- **Correction:** Pass the readings after the baseline explicitly and check that count.
- **Regression test:** Assert `insufficient_data` for baseline-only input. The existing test at `tests/test_capability.py` currently passes baseline as values and would need updating.

### M11. Repeated clicks create duplicate maintenance tasks

- **Evidence level:** Reproduced at the repository layer.
- **References:** `web/src/App.tsx:134`, `services/api/repository.py:174-199`, `infra/postgres/migrations/001_core.sql:191-203`
- **Description:** The browser creates a new idempotency key for every click, and the database has no rule against two open tasks for the same action. Two keys created two tasks. Eight concurrent requests with the **same** key created one, so the idempotency mechanism itself works.
- **Reproduce:** Call `create_task()` twice with different keys.
- **Impact:** Duplicate proposals after a retry or timeout. Each still needs human approval.
- **Correction:** Keep one key per intended action, and add a partial unique index on investigation and action for open tasks.
- **Regression test:** Assert one open task for two keys, and a new task once the first is closed.

### M12. The API can save a model-chosen cause as an investigation report

- **Evidence level:** Model override reproduced with a mock provider. Saving is confirmed by inspection.
- **References:** `services/api/app.py:230-259`, `services/agent/investigate.py:243`, `web/src/App.tsx:138`
- **Description:** The hybrid path correctly locks the deterministic cause. The older `fixed_summary_llm` and `tool_calling_llm` methods remain available to any investigator through the API. On a fixture where the deterministic cause was `instrument_drift`, the mock model's `insufficient_evidence` was accepted as the leading cause. The dashboard shows the newest report, whichever method produced it.
- **Reproduce:** Run `run_model()` on the test snapshot with that reply.
- **Impact:** This contradicts "deterministic attribution remains authoritative". These methods scored 24.69% against 47.53% in Phase 4. The dashboard does not offer them, and they cannot approve maintenance.
- **Correction:** Restrict them to evaluation, or always store and show the deterministic cause as authoritative.
- **Regression test:** Assert that the operational API rejects both methods.

### M13. No service creates anomaly reports from ingested data

- **Evidence level:** Confirmed by inspection.
- **References:** `scripts/seed_dashboard.py:117`, `docs/ARCHITECTURE.md:26`
- **Description:** The only non-test code that inserts anomaly reports is the demo seeding script. Investigations require such a report, so newly ingested measurements can never lead to one.
- **Reproduce:** Search the repository for `INSERT INTO anomaly_reports`.
- **Impact:** The end-to-end path from measurement to investigation is broken between analysis and workflow. The demo does not reveal this.
- **Correction:** State the gap in the README and architecture. Building the missing job is a feature for the owner to authorize.
- **Regression test:** Once built, ingest a drifting series and assert that exactly one report is created.

### M14. The 92% figure describes a method the worker does not run

- **Evidence level:** Confirmed by inspection.
- **Priority:** Release finding, flagged by the owner.
- **References:** `services/analysis/improved.py:123-167`, `services/agent/tools.py:222-274`, `services/agent/investigate.py:346-391`, `services/analysis/warehouse_cohorts.py:39`, `scripts/seed_dashboard.py:39`, `scripts/seed_dashboard.py:110-120`
- **Description:** The 92% result came from the Phase 3 method, using cohorts built from fixture-specific labels. The worker uses a different rule set: a different baseline scale, no CUSUM and no peer gate. Its batch comparison needs a lot literally named `control`. The seeded dashboard mixes the two: its anomaly labels are stored Phase 3 decisions, while investigations opened from them use the worker's rules.
- **Reproduce:** Search for callers of `investigate_v2`. Only evaluation code calls it. Then follow the worker's path through `deterministic()` to `_statistical_drift()`. Compare the SHA-256 of `services/agent/tools.py` with the value in `docs/PHASE4_FREEZE.md`.
- **Impact:** A reader could assume that operational investigations have the Phase 3 performance. The closest measured results for the operational rules are from Phase 4: 47.53% and 41.36% accuracy on its two synthetic sets. Even these are not exact. `services/agent/investigate.py` matches the final Phase 4 freeze hash, but `services/agent/tools.py` does not. It changed before the Git history begins, so the change cannot be inspected here. **No stored evaluation measures the exact operational code.**
- **Correction:** Name the method beside each figure. Unifying the two methods, or measuring the current operational code, would need a new frozen evaluation.
- **Regression test:** Run both methods on shared development cases and record where they disagree.

### M15. The continuous stream is capped at about 200 events/s

- **Evidence level:** Confirmed by inspection. The rate is calculated, not measured.
- **References:** `services/stream/job.py:38`, `services/stream/job.py:67-70`, `compose.yaml:91`, `scripts/benchmark_ingestion_scale.py:199`
- **Description:** The normal service starts a batch every 5 seconds with at most 1,000 offsets. The benchmarks used a run-once mode that starts the next batch immediately, which is how they reached 751–811 events/s.
- **Reproduce:** Read the trigger and offset cap in the referenced lines: 1,000 offsets every 5 seconds is 200 per second.
- **Impact:** A 1M backlog would need at least 83 minutes on the normal service. The Phase 6 rate does not describe that service.
- **Correction:** State this in the documentation. Read the cap from `.env`; it is currently fixed in Compose. Section 8 covers the default.
- **Regression test:** Measure sustained throughput and lag in continuous mode.

### M16. The Ollama benchmark measured hidden reasoning, not the application's setup

- **Evidence level:** Reproduced.
- **References:** `scripts/benchmark_api_model.py:100-102`, `services/agent/providers.py:229-234`
- **Description:** The Phase 6 development probe and the application use different settings. The probe left Qwen3's default reasoning on with a 256-token cap, and did not record it. The application sends `think: false` and allows 1,024 tokens by default. Reasoning tokens count toward the cap, so the probe's results do not describe the application.

| Prompt | Benchmark settings, 256 cap | Reasoning off, 256 cap | Reasoning on, 1,024 cap |
| --- | --- | --- | --- |
| 1 | Hit cap, 9 visible characters | Finished, 107 tokens, 581 characters | Finished, 372 tokens, 659 characters |
| 2 | Hit cap, 355 | Finished, 43 tokens, 291 | Finished, 371 tokens, 589 |
| 3 | Hit cap, 0 | Finished, 96 tokens, 540 | Finished, 375 tokens, 598 |

The visible lengths of 9, 355 and 0 match the Phase 6 artifact exactly.

- **Reproduce:** Send the three benchmark prompts to local Ollama with the benchmark's settings, then with `think: false`, then with a 1,024-token cap. Compare `done_reason` and the visible length.
- **Impact:** The near-empty output is a benchmark configuration problem, not evidence that the application's model output is unreliable. The accepted Phase 4 run had no truncated outputs. This does **not** change the conclusion that an independent LLM accuracy gain has not been demonstrated.
- **Correction:** Set `think` explicitly, and record the finish reason and reasoning length. Leave the application setting as it is.
- **Regression test:** Assert that the benchmark request matches the application's reasoning setting.

### M17. CI fails at test collection

- **Evidence level:** Reproduced by blocking the packages that CI does not install.
- **References:** `.github/workflows/phase1.yml:13-20`, `pyproject.toml`
- **Description:** CI installs the `test` and `ingest` extras but not `api`. Twelve test files fail to import, and pytest exits with code 2 before running anything. The workflow also has no frontend checks and no `uv.lock` install. The later integration step also has no `.env` setup; I did not test whether it needs one.
- **Reproduce:** In a clean environment, install only `.[test,ingest]` and run `python -m pytest -q -m 'not integration'`.
- **Impact:** The first public push would show a failing build.
- **Correction:** Add the `api` extra, and jobs for type check, lint, unit test and build.
- **Regression test:** A clean-environment CI run.

### M18. API failures are neither logged nor distinguishable

- **Evidence level:** Confirmed by inspection. It directly caused H4.
- **References:** `services/api/app.py:103-105`, `services/api/dashboard.py:151`, `services/api/dashboard.py:500`
- **Description:** Unexpected errors become a generic 503 with no log entry. The dashboard turns any exception, including a programming error, into "unavailable" with status 200.
- **Reproduce:** Make the ClickHouse helper raise any exception and call the ingestion route. It returns `status: unavailable` with nothing logged.
- **Impact:** Outages and bugs look the same and leave no trace.
- **Correction:** Log the exception type and request ID without secrets. Catch only expected dependency errors. Return a machine-readable degraded status.
- **Regression test:** Assert a log entry with the request ID, and that a programming error is not reported as an outage.

## 5. Low-severity findings

| ID | Finding | References | Evidence and reproduction | Impact | Correction and test |
| --- | --- | --- | --- | --- | --- |
| L1 | Migration 004 records no version | `infra/postgres/migrations/004_hybrid_agent_method.sql` | Reproduced: versions listed are 1, 2, 3, 5, 6 | Cannot confirm it was applied | Record it; assert all versions |
| L2 | Setup needs six separate migration scripts, and the README quick start runs only the first | `scripts/migrate.sh:4-5`, `README.md:21`, `scripts/start_dashboard.ps1:33-36` | Inspection | A new user following the quick start gets an incomplete schema; the start script ignores the errors | One ordered runner; test a clean install |
| L3 | Job cancellation, failure and retry write no audit record | `services/api/jobs.py:110`, `services/api/jobs.py:161-173` | Inspection | Incomplete history | Add records; assert them |
| L4 | An integer-valued float in `sample_seq` skips the identity check | `services/stream/normalize.py:115`, `services/stream/normalize.py:177` | Reproduced: `sample_seq` as a float is valid, but the check does not run | A wrong ID could pass; the sequence is stored as null | Require a true integer |
| L5 | An unregistered instrument UUID is accepted at the edge | `services/edge/vendors.py:130-132` | Reproduced with a random UUID | Orphan measurements | Flag or quarantine it; test it |
| L6 | The dashboard's date range omits the last second of the final day | `web/src/App.tsx:150` | Inspection: it sends `23:59:59` to an exclusive filter | Rare missing readings | Send the next midnight |
| L7 | A factory-scoped audit view omits job, agent-report and alert records | `services/api/dashboard.py:616-623` | Inspection | Scoped users see partial history | Extend the scope rule; test each type |
| L8 | Agreement pairs the last reading per part with no time limit | `services/api/dashboard.py:442-446` | Inspection | Readings far apart in time can be compared | Add a documented time limit |
| L9 | README says `data/` is ignored by Git, but result files are tracked | `README.md:59` | Inspection | Misleading | Correct the text |
| L10 | Two result files contain an absolute local path, and there is no license | `data/phase6/warehouse_compare_1m.json` | Inspection | Minor, but relevant before publishing | Add a license; write relative paths in future |

## 6. Risks not demonstrated

- **Large investigations:** Snapshots stop at 20,000 factory rows (`services/agent/tools.py:125`), while jobs may cover up to 31 days. At the 1M dataset's density of about 3,700 rows per factory per day, windows beyond roughly five days would fail. I did not run this.
- **Identity:** The API uses one shared token with a configured identity (`services/api/app.py:54-69`). An empty factory list means access to all factories, and nothing separates requester from approver. This is reasonable for one local user but must change before multiple users.
- **Missing evidence:** The Phase 3 method can return `normal_control` when peer, batch or operator evidence is absent (`services/analysis/improved.py:195-198`).
- **Reference readings:** The scheduler reads at most 10,000 instrument and certificate pairs, with no ordering (`services/api/scheduler.py:73`). Beyond that it could raise false missing-verification alerts.
- **Derived events:** These can be published twice after a crash. This is documented, and consumers must deduplicate by `event_id`.
- **Single broker:** Kafka has a replication factor of 1. This is also documented.

## 7. Recommended worker recovery design

Keep the current PostgreSQL queue, leases and fencing. They worked in every test. The smallest robust change is:

1. **Survive outages.** Catch connection errors around each loop iteration. Retry with exponential backoff and jitter, capped at about 30 s. Log the first failure and the recovery.
2. **Keep finished work.** If `complete()` cannot connect, retry it with the same result until the lease expires. The ownership check and the unique job ID make this safe, including when the first commit succeeded but its reply was lost. After reconnecting, check for an existing run before recording a failure.
3. **Separate the two kinds of failure.** A database outage is not a job failure and should not consume a job attempt. Give lost leases their own limit, so a job that crashes the worker still stops eventually.
4. **Clean up exhausted jobs** in one transaction, then claim the next job (M1).
5. **Supervise the process.** Run the worker as a Compose service with a restart policy, or under an equivalent supervisor, with logs kept. Add a heartbeat that the dashboard can show.

A shorter lease with renewal would reduce the 15-minute wait. It adds complexity, so I would defer it until steps 1–5 are measured. A new queue product is not justified.

**Acceptance tests:** database stop while idle, during a job and during completion; worker killed mid-job; lost commit reply; two competing workers; repeated crashes. Each should end with one run or one clearly recorded failure.

## 8. Spark microbatch size

| Offset cap | Batches | Time for 100K |
| ---: | ---: | ---: |
| 1,000 (default) | 102 | 133.163 s |
| 10,000 | 11 | 52.141 s |

The two timings imply roughly 0.89 s of overhead per batch plus about 42 s of fixed time, so gains shrink quickly above 10,000. This simple model underestimates the 1M run (about 940 s against 1,233 s), so it is only a guide.

**Recommendation, accepted by the owner: keep the default at 1,000 until further validation.** The larger cap is worth validating, but the evidence is one reconciled run per setting, on replayed valid data. Before changing it, measure:

- at least three alternating runs at 1,000, 2,500, 5,000 and 10,000;
- peak memory, because each batch is held in Python on a driver with a 1 GB limit (`services/stream/job.py:42-53`);
- replay time and duplicate rows after a crash;
- the 30-second ClickHouse insert timeout (`services/stream/sink.py:43`);
- lag in continuous mode, and a batch with many invalid records.

Fix H2 first. A larger batch puts more records behind each failure.

## 9. Coverage of the 17 requested areas

| Area | Conclusion |
| --- | --- |
| 1. Worker recovery | H1, M1 and section 7 |
| 2. Dashboard performance | H3, H4 |
| 3. Local model reliability | M16. Validation, timeouts and explicit fallback are sound |
| 4. Spark | M15 and section 8 |
| 5. Architecture | The implementation matches the documents except for M13 |
| 6. Distributed correctness | At-least-once delivery with exact canonical reads is sound. H2, M5 and M6 are the gaps |
| 7. Databases | The PostgreSQL/ClickHouse results are mixed and reported fairly. PostgreSQL was faster on 2 of 3 queries at 1M and all 3 at 100K. Its table was narrow and indexed, so this is not an engine ranking |
| 8. Statistics | The formulas for Gauge R&R, control charts, EWMA, CUSUM and Student-t showed no errors on review. 92% is 46 of 50 **observable** cases; overall drift recall is 70 of 243 (28.8%). Every document that quotes 92% labels it as observable, eligible or gate-specific. See M14 |
| 9. Cp/Cpk | The formula is correct. M9 and M10 concern when it is reported |
| 10. Data quality and identity | Exact, factory-scoped aliases are sound. M5, M6, M7, L4, L5 |
| 11. Forecasting | Experimental and read-only, as documented. No chronological leakage found. It missed 14 of 27 eligible crossings: 10 with the linear method and 4 with last-value, which cannot predict a crossing. The rejected change-point detector is used only by evaluation scripts and tests |
| 12. AI security | No code path lets a model approve maintenance. Tools take no arguments and are scoped to one incident. M12 is the exception on cause authority |
| 13. Scheduling | Locking and repeat protection work. M3 and M4 concern missed alerts |
| 14. API and frontend | M8, M11, M18, L6–L8. Version checks reject stale approvals |
| 15. Benchmarks and tests | H4, M16, M17. The only frontend unit test covers one path. No test covers a worker outage |
| 16. GitHub readiness | Not ready: M17, L2, L9 and L10. No secrets matched my pattern scan of the full history. The largest file is 1.2 MB and the repository is 1.9 MB. Commits carry a personal email address, so decide whether to publish it |
| 17. Report | This document |

## 10. Decisions worth keeping

- An append-only attempt ledger with exact canonical views, not reliance on background merges.
- Writing to ClickHouse before committing the Spark checkpoint, with stable attempt IDs.
- Job leases with ownership checks and a unique run per job.
- Idempotency keys protected by a database lock.
- Approval that requires an active operator in the same factory, enforced again by a database constraint.
- A hybrid AI mode that cannot change the deterministic cause and labels its fallbacks.
- Unknown station aliases that are quarantined, not guessed.
- Unfavourable results that are preserved, including the rejected change-point detector and the absence of an LLM accuracy gain.

## 11. Prioritized remediation plan

This is the recommended engineering order. Independently of it, the H4 and M14 claims must be corrected before any public release.

| Order | Work | Findings |
| --- | --- | --- |
| 1 | Quarantine records that crash the normalizer | H2 |
| 2 | Worker survival, supervision and clean job records | H1, M1, L3 |
| 3 | Correct the Phase 6 and drift-recall claims (**release priority**); log and expose degraded responses | H4, M14, M18 |
| 4 | Rewrite the two health queries, then add a short shared cache | H3 |
| 5 | Fix CI and setup before any public push | M17, L1, L2, L9, L10 |
| 6 | Calibration correctness | M2, M3, M4 |
| 7 | Identity and replay | M5, M6, M7, L4, L5 |
| 8 | Results shown to engineers | M8, M10, M11, M12, L6–L8 |
| 9 | Documentation of real scope | M13, M15, M16 |
| 10 | New validation work, separately authorized | M9, Spark cap, anomaly-report generation |

Each step should be its own reviewed change with the regression tests listed above. M5 and M9 alter accepted behaviour and need explicit owner approval.

## 12. Interview concepts from this review

- Why HTTP 200 is not proof of success, and how a benchmark can hide failures.
- Poison messages: one bad record against a whole ordered stream.
- Leases, fencing and unique constraints as protection against duplicate work.
- Why filtering after aggregation prevents a database from using the time window.
- How false alarms accumulate when many control rules are applied to many readings.

## 13. Owner acceptance

The owner accepted this audit on 25 December 2026. The findings, reproduction evidence, limitations and recommended corrections are preserved. The acceptance review made these changes:

- Recorded the acceptance, the two priority release findings and the Phase 7B carry-forward list.
- Narrowed one sentence in H4 about which Phase 6 figures the failed requests affect.
- Corrected M14: the Phase 4 scores are the closest evidence for the operational rules, not an exact measure of the current code.
- Added explicit reproduction steps to seven findings, taken from the evidence already gathered.
- Clarified the setting difference in M16 and made some references more precise.

The Phase 6 report and artifacts were not edited. The H4 erratum is remediation work and remains to be done.
