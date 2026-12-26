# Phase 6 benchmark report — synthetic local stack

**Status:** The owner-specified **additional Phase 5B benchmark scope** is complete on the local synthetic stack. The separately authorized Phase 6 scale, performance and reliability measurements are recorded below for owner review. **Phase 6 is not accepted**, and no Phase 7 implementation was started. Accepted Phase 1–5B statistical and model behavior was not tuned or changed. No real manufacturing performance or reliability claim is made.

The protocol was recorded in `PHASE6_BENCHMARK_FREEZE.md` before the measured runs. Benchmarks used Python 3.13.14 on Windows with an Intel Core Ultra 9 285 (24 cores / 24 logical processors), 34,043,850,752 bytes of RAM, Docker 29.6.2 and the local PostgreSQL/ClickHouse/Kafka stack. The host was not isolated from other workloads; three warm-run timings per size and single live restart/browser observations are descriptive rather than capacity estimates. Raw run artifacts and commands are listed below. The accepted Phase 5B final evaluation was read only at SHA-256 `be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa`.

## 1. Data-quality stress test

The deterministic harness used 120, 1,200 and 6,000 source attempts. Each 12-attempt block contained three spelling variants of one station, an alias collision in another factory, missing operator/batch/environment metadata, unknown and ambiguous aliases, unsupported version, numeric-type drift, unexpected unit, a repeated delivery and a same-ID/different-payload conflict. Expected IDs and dispositions stayed in the benchmark harness; they were not passed to the edge registry or stream normalizer. Unknown/ambiguous aliases went to local edge quarantine; schema/type/unit changes went to stream quarantine. Valid raw events retained original source provenance.

| Source attempts | Expected valid | Expected invalid | Valid acceptance | Invalid rejection | Correct alias resolutions | Incorrect merges | Quarantine decisions correct | Expected/actual canonical IDs | Canonical ID mismatches |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 120 | 70 | 50 | 70/70 | 50/50 | 60/60 | 0 | 120/120 | 40/40 | 0 |
| 1,200 | 700 | 500 | 700/700 | 500/500 | 600/600 | 0 | 1,200/1,200 | 400/400 | 0 |
| 6,000 | 3,500 | 2,500 | 3,500/3,500 | 2,500/2,500 | 3,000/3,000 | 0 | 6,000/6,000 | 2,000/2,000 | 0 |

The accepted valid attempts had 10, 100 and 500 missing values **for each** optional operator, batch and environment field, respectively. Per-field completeness was 60/70, 600/700 and 3,000/3,500 (85.7%). Defect classes are controlled fixture categories, so 100% correctness here does not estimate real vendor error rates or fuzzy identity accuracy. Duplicate deliveries were collapsed and conflicting valid payloads excluded by canonical-ID reconciliation. No unrelated factory instruments merged.

The first timing artifact compared full normalization against JSON parse plus SHA-256 only. A second, preserved run added direct schema validation timing without changing workloads or accepted logic:

| Source attempts | Parse + hash median | Parse + hash + schema median | Added schema time | Full normalize median | Full / parse + hash |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 120 | 1.582 ms | 19.051 ms | 17.469 ms | 37.027 ms | 23.4× |
| 1,200 | 4.794 ms | 174.333 ms | 169.539 ms | 303.622 ms | 63.3× |
| 6,000 | 24.656 ms | 1,044.148 ms | 1,019.492 ms | 1,659.472 ms | 67.3× |

The added schema time is approximately 0.17–0.20 ms per raw event after edge alias rejects. Full normalization includes contract, provenance, identity, unit, range, timing and derived-event work; it is **not** an isolated schema-validation cost or a measured Kafka/Spark throughput. Timing ratios varied substantially between the two runs under host contention. The raw timing samples remain in both artifacts.

## 2. Calibration job reliability

The unchanged deterministic alert rules generated four alert types per synthetic instrument/task pair:

| Instruments / tasks | Alerts computed | Median in-memory rule latency |
| ---: | ---: | ---: |
| 100 / 100 | 400 | 0.853 ms |
| 1,000 / 1,000 | 4,000 | 9.236 ms |
| 5,000 / 5,000 | 20,000 | 41.020 ms |

On the seeded local PostgreSQL database, the first daily scan took **83.007 ms** and inserted two new alerts. Two concurrent repeat calls completed in 10.809 ms wall time with `already_completed` and `busy` outcomes; a later repeat took 14.369 ms and inserted none. An expired run-lease recovery completed in 101.008 ms with `succeeded` status and no additional alert. Alert fingerprints had **zero duplicates**, and maintenance-task count stayed **10 before / 10 after**. These are one local live scan and one simulated expired lease, not a distribution of restart delays. The benchmark used UTC run dates; alert records retain factory-local dates.

An operational limitation appeared when the main Compose database stack was intentionally stopped for isolated migration checks: the separate investigation worker process exited and needed a manual restart. A three-test browser run during that outage recovery had two passes and one investigation timeout; after restarting the worker, the investigation test passed and then the full three-test suite passed. The PostgreSQL job queue retained work, but this setup does **not** provide automatic worker process supervision after a database outage. This finding is separate from the calibration scheduler's expired-lease recovery and should be addressed before any production-like reliability claim.

## 3. Forecasting performance

No forecast parameter was changed. The frozen Phase 5B evaluation contains 120 cases, **64 eligible** and **56 abstentions** (46 already measured tolerance breaches, 10 abrupt-change guards). Among eligible cases, the selected policy had **13 true-positive, 0 false-positive, 14 false-negative and 37 true-negative** future five-reading crossing outcomes: precision 100% on 13 warnings and recall 48.15% on 27 eligible crossings. There were **80** future crossings across all cases, including 53 in abstained histories. A short eight-reading development fixture returned `insufficient_history`. Forecast output creates **zero maintenance actions by architecture**; zero model false warnings in this small eligible final set must not be read as validated maintenance specificity.

The table below is the unchanged frozen chronological rolling-origin *test* result. Every method sees the same eligible origin-target pairs at a given horizon; the selected policy is evaluated separately above. Last observation and historical mean are simple baselines. The mean's zero false warnings at horizon five came with 65 missed crossing origins, so it did not provide better warning behavior.

| Method | Horizon (readings) | Test predictions | MAE | RMSE | False warning origins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Last observation | 1 | 960 | 0.04454 | 0.05541 | 30 |
| Historical mean | 1 | 960 | 0.07818 | 0.10437 | 0 |
| Linear trend | 1 | 960 | 0.03533 | 0.04648 | 3 |
| Exponential smoothing | 1 | 960 | 0.03497 | 0.04346 | 3 |
| Last observation | 3 | 832 | 0.04416 | 0.05591 | 24 |
| Historical mean | 3 | 832 | 0.08082 | 0.10839 | 0 |
| Linear trend | 3 | 832 | 0.03551 | 0.04699 | 4 |
| Exponential smoothing | 3 | 832 | 0.03627 | 0.04484 | 3 |
| Last observation | 5 | 704 | 0.04497 | 0.05626 | 17 |
| Historical mean | 5 | 704 | 0.08322 | 0.11132 | 0 |
| Linear trend | 5 | 704 | 0.03485 | 0.04599 | 3 |
| Exponential smoothing | 5 | 704 | 0.03681 | 0.04574 | 3 |

Linear and smoothing methods lowered pooled eligible-case MAE against last observation by about 18–23% by horizon. This **does not demonstrate an operational improvement** for the selected policy because crossing recall is low and abstention is high. On 30 separate 60-reading development histories, computation took 286.618 ms per 30-history batch (median of three warm runs), or **9.554 ms per history**; the earlier timing artifact measured 7.700 ms per history. These are in-process computation times, excluding evidence queries and API/network latency. Forecasting remains experimental, read-only and unable to trigger maintenance.

## 4. Dashboard-to-source reconciliation

The live warehouse benchmark inserted separate 2022 event-time cohorts, outside accepted evaluation windows. Each cohort included duplicate delivery, same-ID conflict, invalid unit, missing optional metadata and late arrival. The first attempted run wrote a 120-primary-event cohort for an instrument absent from the seeded PostgreSQL registry, then the API correctly returned 404 for its instrument detail. The harness was corrected to select a registered instrument. That first append remains in the warehouse, so the **factory-wide** January total is 222 rather than the final run's 111 canonical instrument measurements. All factory totals below were independently queried from the live warehouse and matched by API and rendered dashboard; no contaminated cohort was hidden or silently discarded.

| Primary events | Attempt rows | Invalid unit / duplicates / conflicts | Expected canonical IDs for registered instrument | API paginated IDs | Factory-wide warehouse = API = rendered completeness | Canonical ID mismatches | Median ingestion API latency | Median measurement-page latency |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 120 | 128 | 6 / 5 / 3 | 111 | 111 | 222 | 0 | 300.266 ms | 212.078 ms |
| 600 | 636 | 30 / 24 / 12 | 558 | 558 | 646 | 0 | 244.775 ms | 191.410 ms |
| 1,200 | 1,272 | 60 / 48 / 24 | 1,116 | 1,116 | 1,216 | 0 | 262.648 ms | 174.763 ms |

Four factory-wide metadata values (measurement count, missing operator, missing batch, missing environment) matched independent ClickHouse queries at each size; all three browser-rendered completeness counts matched those independent values. The browser's inclusive end-date control was initially compared with the API's exclusive midnight end timestamp, producing a test failure; the benchmark filter was corrected to select the same day, without changing product behavior. API latencies are medians of three local HTTP requests; page latencies cover one to three pages, and browser filter-to-render samples include interaction and competing test load. Correctness is a set/count equality, separate from these timings. Existing rows in the shared warehouse and host contention limit cross-size latency comparisons.

## 5. Process capability

The unchanged Cp/Cpk function was checked against the hand formula for alternating 9/11 readings: moving-range sigma = 2/1.128; with engineering LSL 0 and USL 20, **Cp = Cpk = 1.88**. Absolute numerical error was zero at displayed precision for stable 40-, 400- and 4,000-reading synthetic instrument/batch cohorts. Their second-run median in-process calculation times were **0.060, 0.414 and 3.884 ms** respectively. An eight-reading fixture returned `insufficient_data`; a shifted 40-reading fixture returned `unstable` with both indices withheld. These timings exclude warehouse reads and API work.

Two representative cohorts from the seeded **synthetic** warehouse used the configured R01 demonstration specification LSL 93 / USL 95. The selected 76-reading instrument cohort had 40 baseline and 36 study readings, no detected stability signals, Cp 6.130 and Cpk 6.020; calculation median 0.027 ms. A 144-reading batch cohort pooled instruments, had 40 baseline and 104 study readings, **42 stability signals**, and correctly withheld Cp/Cpk; calculation median 0.058 ms. The instrument's large indices are not a process certification: specification provenance, normality, gauge error and real-world stability remain unvalidated. Pooling instruments in a batch can violate capability assumptions, which the unstable result exposed.

## Tests, artifacts and limits

- Python regression: **96 passed, 13 default opt-in skips**. The four previously deferred isolated Compose migration checks ran with `OPTITRACE_INTEGRATION=1`: **4 passed** in 19.74 seconds. The main Compose database stack returned healthy afterward.
- Frontend type check, lint, one component test and production build passed. Browser benchmark alone passed, and after restoring the worker the full three-test Playwright suite passed. The earlier two-pass/one-timeout run remains a documented infrastructure finding.
- The source-only accepted Phase 5 snapshot, 25 Phase 3/4 evaluation artifacts, six Phase 5 screenshots, Phase 5B development diagnostic and frozen final evaluation are preserved. New supplemental benchmark files do not overwrite any of them.
- `data/phase6/supplemental_phase5b_core.json` and `supplemental_phase5b_core_v2.json` preserve both quality/forecast/capability runs; `supplemental_phase5b_scheduler.json`, `supplemental_phase5b_dashboard.json`, `supplemental_phase5b_render.json` and `supplemental_phase5b_live_capability.json` contain live timings and case/size results.

From `<LOCAL_PROJECT>` with the local stack and configured API token, reproduce the measured subset:

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_phase6_phase5b --output data/phase6/supplemental_phase5b_core_v2.json
.\.venv\Scripts\python.exe -m scripts.benchmark_phase6_scheduler --output data/phase6/supplemental_phase5b_scheduler.json
$env:PHASE6_BENCHMARK_TOKEN=$env:OPTITRACE_API_TOKEN
.\.venv\Scripts\python.exe -m scripts.benchmark_phase6_dashboard --output data/phase6/supplemental_phase5b_dashboard.json
.\.venv\Scripts\python.exe -m scripts.benchmark_phase6_live_capability --output data/phase6/supplemental_phase5b_live_capability.json
cd web
npx playwright test e2e/phase6_benchmark.spec.ts
```

The dashboard benchmark appends new synthetic rows on each rerun, so factory-wide totals and latencies can differ; independent same-window reconciliation is the correctness test. The scheduler benchmark uses fixed future run dates and will return `already_completed` on a second execution; use a fresh isolated database to reproduce first-run alert insertion latency. To reproduce the four isolated migration checks, first release the main stack's host ports in a controlled test window, set `OPTITRACE_INTEGRATION=1`, run `.\.venv\Scripts\python.exe -m pytest -q tests/test_migrations_integration.py`, then restore the main stack. The isolated test fixture creates and removes only its own Compose project.

The supplemental data-quality workload was 6,000 events and the supplemental warehouse/dashboard cohort was 1,200 primary events. Those results by themselves do not establish 1-million-event throughput, outage survival without process supervision, model improvement, calibrated forecasts or real manufacturing validity. The Phase 5B feature acceptance decision is unchanged. The separate scale and reliability results follow.

## 6. One hundred thousand and one million measurement pipeline runs

The second protocol was frozen in `PHASE6_PERFORMANCE_FREEZE.md` before the scale runs. It reused the existing one-million-record operational simulator file (seed 20260101, SHA-256 `0db1a155b4834057c2c96852b3889ffcfabc4034b967f452a47fb0b026221fca`). The first 100,000 lines formed the smaller cohort. Only operational measurements were read; restricted truth and fault labels were not opened. The harness transformed each source record to the documented Aster input fields, so it created a new measurement identity in a unique benchmark session while preserving the source values and cohort. Each run used the existing SQLite edge collector, a unique 24-partition Kafka topic, the unchanged Spark local[2] availableNow job with a 1,000-offset trigger cap, and ClickHouse attempt/canonical views. Edge ingest, outbox publishing and Spark were run **sequentially** to separate stage costs. Therefore full wall throughput is a conservative staged-path observation, not continuous overlapped production capacity.

| Cohort | Edge accepted / seconds / rate | Kafka acked / seconds / rate | Spark seconds / rate / committed batches | Full wall seconds / rate | Warehouse attempts / valid / distinct IDs / canonical |
| --- | --- | --- | --- | --- | --- |
| 100,000 | 100,000 / 122.31 / 817.57/s | 100,000 / 79.53 / 1,257.33/s | 133.16 / 750.96/s / 102 | 337.89 / 295.96/s | 100,000 / 100,000 / 100,000 / 100,000 |
| 1,000,000 | 1,000,000 / 590.09 / 1,694.67/s | 1,000,000 / 822.16 / 1,216.31/s | 1,233.13 / 810.95/s / 1,011 | 2,649.04 / 377.49/s | 1,000,000 / 1,000,000 / 1,000,000 / 1,000,000 |

Both edge stores reported zero local quarantine; Kafka end offsets matched the acknowledged counts; both warehouse topics had zero invalid attempts and exact canonical counts. A deterministic first-100-ID sample from each acknowledged edge store had 100/100 matching distinct warehouse IDs and 100/100 canonical IDs. The 1M input's computed SHA-256 exactly matched the frozen source hash; the 100K prefix hash is in its summary. No count discrepancy was hidden. The original simulator device dates were historical relative to benchmark collection time, so **100,000/100,000 and 1,000,000/1,000,000 attempts were marked late arrival** while remaining valid; neither cohort represents normal live-event timing.

Collector-to-warehouse latency, measured from the newly assigned collector timestamp to ClickHouse ingest, was 231.18 / 246.93 / 249.05 seconds at p50/p95/p99 for 100K, and 1,745.39 / 2,017.86 / 2,039.50 seconds for 1M. These values include intentional edge queuing before Kafka publication and all stage waits; they are not device-to-warehouse latency or a steady streaming service-level objective. The raw quantile values, each stage, source hashes, checkpoints and unique topics are in `data/phase6/scale_100k_summary.json` and `scale_1m_summary.json`, with full Spark and resource logs under their run directories.

The predeclared 10M stretch gate required 1M reconciliation **under 30 minutes** and at least 40 GiB free. The 1M run reconciled in **44.15 minutes**; its sampled minimum disk free was 70.001 GiB. The time condition failed, so 10M was **not attempted**. The read-only `phase6_result_checks.json` confirms both scale reconciliations, all six PostgreSQL/ClickHouse result comparisons, and this gate decision. No 10M throughput or storage claim is inferred.

### Resource observations

The host had an Intel Core Ultra 9 285 (24 logical processors), 34,043,850,752 bytes of RAM, NVIDIA GeForce RTX 5070 Ti (16,303 MiB reported VRAM), Python 3.13.14 and Docker 29.6.2. The local stack used PostgreSQL 17.6, ClickHouse 25.8.11.66 and Kafka 4.1.2. Docker CPU percentages use a multicore convention and can exceed 100%. All peaks are sampled observations, not guaranteed instantaneous maxima. The 100K sampler covered the three persistent containers but missed the transient Spark runner; the 1M sampler included Spark. Other host activity was not isolated.

| Run | Container | Observed peak CPU | Observed peak memory |
| --- | --- | ---: | ---: |
| 100K | Kafka | 244.60% | 714.4 MiB |
| 100K | ClickHouse | 84.73% | 1,328.1 MiB |
| 100K | PostgreSQL | 1.51% | 28.9 MiB |
| 1M | Kafka | 152.47% | 2,300.9 MiB |
| 1M | ClickHouse | 285.70% | 2,654.2 MiB |
| 1M | Spark runner | 123.66% | 2,139.1 MiB |
| 1M | PostgreSQL | 3.23% | 36.8 MiB |

The 1M host samples peaked at 41% total CPU and reached **1.835 GiB minimum free physical memory**. Disk free reached 75.617 GiB for 100K and 70.001 GiB for 1M. During 100K, Kafka and ClickHouse volume directory sizes increased by 708,134,769 and 363,241,854 bytes; during 1M, by 2,556,598,588 and 1,186,198,306 bytes. These are whole-service directory changes, including derived Kafka topics, background merges and shared data, not per-measurement storage coefficients. Raw 15-second samples and before/after directory sizes remain in `scale_1m_host_resources.jsonl`, `scale_1m_all_container_resources.jsonl`, and both `scale_*_resources.json` summaries.

## 7. PostgreSQL and ClickHouse query comparison

A disposable **logged PostgreSQL table** received the same cohort's factory, instrument, device time and numeric reading. It was indexed by instrument after load and analyzed; the table was dropped after each run. Copy plus index/analyze took 0.524 + 0.083 seconds for 100K, and 4.158 + 0.547 seconds for 1M. Table sizes before drop were 10,371,072 and 100,868,096 bytes. ClickHouse queries selected valid rows from the existing shared attempt table by unique topic. Counts, factory counts and six-decimal means, and the sampled instrument count and mean agreed at both sizes. Four alternating read samples per query are retained in `warehouse_compare_100k.json` and `warehouse_compare_1m.json`.

| Cohort | Query | PostgreSQL median | ClickHouse median |
| --- | --- | ---: | ---: |
| 100K | Count | 3.48 ms | 21.87 ms |
| 100K | Factory group count/mean | 10.48 ms | 13.70 ms |
| 100K | Indexed instrument count/mean | 1.63 ms | 12.75 ms |
| 1M | Count | 15.99 ms | 28.54 ms |
| 1M | Factory group count/mean | 36.95 ms | 24.57 ms |
| 1M | Indexed instrument count/mean | 7.40 ms | 23.81 ms |

The results are **mixed**: ClickHouse was faster on the 1M factory grouping; PostgreSQL was faster on the other tested reads. This is an as-deployed layout comparison on one host, not a universal engine ranking or a storage-efficiency comparison. PostgreSQL had a narrow dedicated indexed table; ClickHouse had a wider shared append-only attempt table and topic filtering outside its primary sort prefix. The test did not include equivalent physical layouts, concurrent writers for both systems or repeated cold starts. PostgreSQL remains the operational database, not the production measurement warehouse.

## 8. Concurrent API reads and local model inference

The fixed read-only API workload made **60 requests per level** at concurrency 1, 4 and 16 across overview, inventory, ingestion health, calibration alerts and instrument detail. No approval or maintenance mutation was used. The first run occurred during 1M edge ingestion before that topic entered ClickHouse; the second ran after 1M warehouse reconciliation. All 360 requests returned HTTP 200; per-request status, response bytes and latency are retained.

| Warehouse state | Concurrency | Requests/s | p50 / p95 / p99 latency | Non-200 |
| --- | ---: | ---: | --- | ---: |
| Before 1M warehouse ingest | 1 | 7.79 | 43.54 / 517.21 / 602.63 ms | 0/60 |
| Before 1M warehouse ingest | 4 | 19.76 | 56.53 / 866.76 / 979.54 ms | 0/60 |
| Before 1M warehouse ingest | 16 | 20.76 | 92.69 / 2,326.14 / 2,493.43 ms | 0/60 |
| After 1M warehouse ingest | 1 | 5.71 | 45.03 / 804.56 / 845.46 ms | 0/60 |
| After 1M warehouse ingest | 4 | 8.85 | 77.44 / 1,962.82 / 2,080.73 ms | 0/60 |
| After 1M warehouse ingest | 16 | 3.63 | 138.27 / 15,895.00 / 16,087.12 ms | 0/60 |

The ingestion-health route dominated the slow tail: its 12 calls at concurrency 16 averaged **2,134.7 ms before** and **14,665.4 ms after** the 1M ingest; the other four post-ingest route averages were 55.5–185.7 ms. That route performs five ClickHouse reads, including canonical metadata, per request. This is a confirmed performance bottleneck for the synthetic local host, despite zero errors in this small request sample. `api_concurrency_during_1m.json` and `api_concurrency_after_1m.json` retain every observation. The configured client timeout was 20 seconds; the 16-second p99 approaches that bound.

Local Ollama on `127.0.0.1:11434` supplied `qwen3:14b`, digest `bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8`, Q4_K_M quantization, model-advertised 40,960-token context and a benchmark `num_ctx=8192`, temperature 0, `num_predict=256`. Three generic development prompts, **not frozen incidents**, took 13.02 seconds cold (9.254-second reported load) and 3.22/3.23 seconds warm. Output rates were 76.23/81.30/80.95 generated tokens/s; each hit 256 generated tokens. The sampled RTX 5070 Ti memory used went from 1,306 MiB before load to 11,562 MiB afterward. Only one prompt produced substantial visible text (355 characters); the others yielded 9 and 0 characters at this cap. These are inference performance observations, not successful investigation completions, accuracy measurements, or evidence for LLM improvement. No paid provider was called. `ollama_local_development.json` preserves counts, times, digest, parameters and GPU observations.

## 9. Fault tolerance and worker reliability finding

The real Kafka outage benchmark used one durable edge record on a unique topic. A broker stop took 1.460 seconds; publish failed after 2.022 seconds and left the record **pending**. Broker readiness returned 4.015 seconds after start, and one publish acknowledgment took 1.037 seconds. Kafka offsets and ClickHouse subsequently held exactly one valid distinct event. The wrapper initially labeled this attempt failed because it formatted a relative Spark log path after a successful Spark exit. `kafka_outage_recovery.json` preserves that failure; the separate read-only `kafka_outage_reconciliation.json` confirms 1/1/1 warehouse attempts/valid/IDs without repeating the outage. The wrapper path was corrected for reproducibility, with no pipeline change.

The existing opt-in Phase 2 crash/replay integration test ran on a new Phase 6 output path and passed in **82.74 seconds**. A simulated broker connection failure was detected in 2.022 seconds and an edge replay acknowledged in 0.525 seconds. A crash after external ClickHouse write but before Spark checkpoint replayed in 7.065 seconds. A real ClickHouse stop caused a failed Spark run in 10.369 seconds; restored processing completed in 6.875 seconds. It left 16 physical attempt rows for nine distinct Kafka attempts, including seven physical duplicate rows, while retaining four expected unique valid canonical measurements, one quarantine and one explicit conflicting measurement, with zero missing valid records. This demonstrates the designed at-least-once attempt ledger and canonical deduplication in this small synthetic fault case. The prior `data/phase2/integration_result.json` remained at SHA-256 `bb75ccf61e008bcbc29907b347b30498fe9567c33eabd218b9049a8b7299a568`.

### Confirmed investigation worker exit — Phase 7 independent review

The original finding arose when the main Compose PostgreSQL stack was stopped for isolated migration checks. The separate investigation worker exited; a browser investigation timed out until the worker was manually restarted. **The original worker's stdout/stderr was not redirected**, so its exact original exception is unavailable. The queued investigation `629b4bdb-7d4b-477d-b907-ed8d066995a3`, created at 21:51:19 UTC, remained in PostgreSQL and succeeded after restart at 21:52:24 UTC with **one attempt and one agent run**. The three browser workflows passed after manual recovery.

A controlled reproduction on 25 December at 22:59 UTC started a second logged worker, confirmed it was alive, and stopped PostgreSQL while its queue was empty. The worker exited with code **1** 4.257 seconds after the stop. The captured traceback at `data/phase6/worker_postgres_outage_worker_failure.log` ends in `psycopg.OperationalError: connection failed ... 127.0.0.1:5432 ... Connection refused (10061)`. The call path is `services/api/jobs.py:220 main → claim → Repository._connect`; the scheduler scan has an exception handler, but the polling `claim()` call is outside it. The recovery run started PostgreSQL, which became queryable in 1.355 seconds, and manually launched a worker that remained alive after three seconds. The API `/health/ready` returned 200 afterward.

Before and after that controlled stop, job states remained **14 succeeded / 1 failed**, with **17 attempt rows, 14 run rows, zero duplicate-run job IDs, and no queued or running jobs**. Thus this reproduction observed **no in-progress interruption, no job loss and no duplicate run**; it does **not** prove what happened to any unknown in-progress job in the original unlogged outage. The original queued job's one successful attempt is direct evidence of pending-job preservation for that case, not a global guarantee. The queue's 15-minute lease and attempt ledger could reclaim a running job after expiry; that path was not exercised in this reproduction.

Manual recovery in this environment is: start PostgreSQL (`docker compose start postgres`), verify `/health/ready`, restart `.venv\Scripts\python.exe -m scripts.serve_worker` under a persistent process manager, then inspect queued/running jobs, expired leases, attempt rows and `investigation_agent_runs` before retrying any case. Do not replay a succeeded job blindly. Potential mechanisms for **Phase 7 independent review** include supervising and restarting the process, handling transient `claim()` connection errors with bounded backoff, worker liveness checks, and explicit lease/restart tests for in-progress jobs. No speculative worker fix or Phase 7 implementation was made.

## 10. Performance decision, tests and reproduction

The frozen 1,000-offset Spark run used 102 committed microbatches and 133.163 seconds for 100K. A separate 100K topic replay with a benchmark-only 10,000-offset cap used **11 microbatches, 52.141 seconds, and exact 100,000/100,000/100,000 attempt/valid/distinct-ID reconciliation**: 2.554× faster Spark wall time on this cohort. An initial replay also exited Spark successfully in 51.636 seconds but its wrapper failed on a relative log path before warehouse verification; `spark_offsets_10000_100k.json` retains that failed attempt, while `_v2.json` is the reconciled run. The operational default remains 1,000 because larger batch memory, failure replay cost, end-to-end latency and other cohort behavior have not been validated. This is evidence for a targeted follow-up, not a silently deployed optimization. The API ingestion-health route is a second measured candidate; no query or accepted statistical/AI behavior was changed to hide its 15.90-second p95 at concurrency 16.

The full default Python suite passed **96 tests, 13 opt-in skips** (one dependency deprecation warning). The real Phase 2 fault/recovery test passed **1**; the real reference-ingestion integration test passed **1** in 15.68 seconds. The four isolated Compose migration checks passed earlier in the supplemental Phase 5B gate and were not repeated. Supplemental frontend type, lint, component, build and browser checks remain as recorded above. After the controlled PostgreSQL stop, API readiness was 200 and the manually recovered worker was running. No additional statistical/model tuning was performed.

From `<LOCAL_PROJECT>`, with the documented local stack, project `.venv`, `.env` database configuration and a separately configured local API token, reproduce the Phase 6 measurements in controlled windows. Use **new output names** to preserve the measured artifacts. The fault commands intentionally stop services and should run after ingestion finishes:

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_ingestion_scale --size 100000 --output data/phase6/repro_scale_100k_summary.json
.\.venv\Scripts\python.exe -m scripts.benchmark_ingestion_scale --size 1000000 --output data/phase6/repro_scale_1m_summary.json
.\.venv\Scripts\python.exe -m scripts.verify_scale_samples --summary data/phase6/repro_scale_1m_summary.json --output data/phase6/repro_scale_1m_id_sample.json
$scale = Get-Content data/phase6/repro_scale_1m_summary.json -Raw | ConvertFrom-Json
.\.venv\Scripts\python.exe -m scripts.benchmark_warehouse_compare --size 1000000 --topic $scale.topic --output data/phase6/repro_warehouse_compare_1m.json
.\.venv\Scripts\python.exe -m scripts.benchmark_spark_batch_size --source-summary data/phase6/repro_scale_100k_summary.json --output data/phase6/repro_spark_offsets_10000_100k.json
.\.venv\Scripts\python.exe -m scripts.benchmark_api_model --mode api --output data/phase6/repro_api_concurrency.json
.\.venv\Scripts\python.exe -m scripts.benchmark_api_model --mode ollama --output data/phase6/repro_ollama_local.json
.\.venv\Scripts\python.exe -m scripts.benchmark_kafka_outage --output data/phase6/repro_kafka_outage.json
$env:OPTITRACE_PHASE2_INTEGRATION='1'; $env:OPTITRACE_PHASE2_RESULT_PATH='data/phase6/repro_phase2_fault_recovery.json'
.\.venv\Scripts\python.exe -m pytest -q tests/test_phase2_integration.py
.\.venv\Scripts\python.exe -m scripts.benchmark_worker_outage --output data/phase6/repro_worker_postgres_outage.json
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.verify_phase6_results --output data/phase6/repro_phase6_result_checks.json
```

For host and transient Spark-container samples, run this in a **second PowerShell session while the 1M job is active**:

```powershell
.\scripts\sample_scale_resources.ps1 -Summary data/phase6/repro_scale_1m_summary.json -HostOutput data/phase6/repro_scale_1m_host_resources.jsonl -ContainerOutput data/phase6/repro_scale_1m_container_resources.jsonl
.\.venv\Scripts\python.exe -m scripts.summarize_scale_resources --summary data/phase6/repro_scale_1m_summary.json --host-jsonl data/phase6/repro_scale_1m_host_resources.jsonl --container-jsonl data/phase6/repro_scale_1m_container_resources.jsonl --output data/phase6/repro_scale_1m_resources.json
```

The cross-artifact verifier reads the **preserved named results**; adapt its input directory or filenames when checking a new reproduction. The run-specific Kafka topics/checkpoints are generated anew and append data; do not expect byte-identical timing or whole-service storage changes on replay. The first two jobs do not automatically start the API, Ollama or a supervised worker; use the documented local setup. The accepted Phase 5 source snapshot, 25 Phase 3/4 evaluation files, six screenshots, Phase 5B final/development files and supplemental result files are checked against their recorded hashes in the new `PHASE6_INTEGRITY.json` manifest. That manifest also records hashes of new benchmark artifacts and this report. No real factory workload, sustained multi-host availability, production security certification or independent LLM value is established. **The additional Phase 5B benchmark scope is complete; broader Phase 6 acceptance remains for the owner. Do not begin Phase 7.**
