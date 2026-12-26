## Phase 7A independent audit owner acceptance

The owner accepted the Phase 7A independent engineering audit on 25 December 2026. Findings, evidence, limitations and recommended corrections are in `PHASE7_REVIEW.md`. Two findings are flagged as release priorities: the Phase 6 benchmark counted HTTP 200 responses without data as successes (H4), and the evaluated drift algorithm is not the operational one (M14). The calibration findings (M2–M4) and the missing automatic anomaly generation (M13) are carried forward to Phase 7B. The Spark offset cap stays at 1,000 until further validation. Original Phase 6 artifacts are unchanged. No fix was implemented, and Phase 7B requires explicit authorization.

## Phase 6 and Phase 6B owner acceptance — synthetic local-stack scope

The owner accepted Phase 6 and Phase 6B. Phase 6 acceptance covers the measured synthetic local-stack benchmarking scope only; the original unfavorable results, recovery limitations and artifact hashes remain unchanged. The four independent Phase 7 priorities are investigation worker recovery, ingestion-health API latency, local model output reliability, and Spark microbatch configuration trade-offs. No correction was implemented under this acceptance. The genuine accepted Phase 5 source archive forms the first post-development Git import; the current accepted Phase 5B/6 source forms the second. No unavailable historical source state was reconstructed. The Git checkout is canonical for Phase 7; the original project is retained as a backup. Phase 7A still requires explicit authorization.

# Engineering log

## Supplemental Phase 6 benchmarks of accepted Phase 5B behavior

The owner specified additional performance and reliability checks for the accepted Phase 5B capabilities. We froze the sizes and methods in `PHASE6_BENCHMARK_FREEZE.md`, created benchmark-only scripts, and left statistical and model decision code unchanged. The data-quality harness passed all scripted validity, alias-resolution, quarantine and canonical-ID checks at 120, 1,200 and 6,000 attempts, but full normalization cost 23–67 times a JSON parse/hash proxy on this host. A second preserved timing run isolated schema checking more directly; this is an engineering overhead finding, not a measured end-to-end ingest throughput claim. Forecasting's old frozen low recall and high abstention remain unchanged; a 30-history in-process timing does not justify operational maintenance warnings.

The dashboard benchmark exposed two harness assumptions, both preserved in the report: its first 120-event insert used an instrument absent from the PostgreSQL seed (the API correctly returned 404), and its first browser comparison used an inclusive UI end day against an exclusive API midnight end. The corrected harness selects a registered instrument and equivalent date windows. It retains the first warehouse append in independent factory totals rather than concealing it. Counts and ID sets reconciled at each tested size, while API latency and browser render latency were recorded separately. A real seeded batch cohort produced 42 stability signals, so Cp/Cpk was correctly withheld despite fast calculation and a stable synthetic instrument cohort.

The four scheduled isolated Compose migration checks passed. Stopping the main database stack for them caused the separately launched investigation worker to exit. Its durable queue retained work, but a subsequent parallel browser run timed out on investigation completion until the worker was restarted manually; the full three-test browser suite then passed. The calibration scheduler's simulated expired-lease recovery and zero duplicate alert fingerprints do **not** establish automatic worker process supervision. This deployment limitation must remain visible in any future reliability review. The supplemental report is `PHASE6_REPORT.md`; it does not change the owner-accepted Phase 5B behavior or claim broader Phase 6 acceptance.

## Phase 5B owner acceptance — synthetic MVP feature scope closed

The owner accepted Phase 5B after reviewing the final synthetic evaluation. Cp/Cpk, station identity normalization, metadata handling, schema validation, scheduled calibration alerts and dashboard reconciliation are accepted for the synthetic MVP. This is a software milestone, not real manufacturing validation. Feature development for the synthetic MVP is complete. The earlier entries below record findings and statuses at the time they were written; this owner decision supersedes their pending-review wording.

Forecasting remains **experimental and read-only**. It cannot automatically create or approve maintenance. Its frozen result, including 14 missed crossings among 27 eligible positive cases and 56 abstentions among 120 cases, remains preserved. The unsuccessful change-point diagnostic (18 false alerts among 60 clean cases) also remains preserved and excluded from operational decision-making. This acceptance authorizes no additional statistical or model tuning, and it does not change the deterministic attribution authority or human maintenance approval boundary.

The accepted Phase 5 source archive and SHA-256 manifest remain the regression baseline. At this acceptance record, all 25 Phase 3/4 evaluation files still matched the manifest; the Phase 5 archive hash remained `b309ae16ac96a003aa56f31cbcd9bf716310868c4dbb9f20c7201fba690d1451`, and the frozen Phase 5B final evaluation hash remained `be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa`. No source or evaluation artifact was regenerated for this decision.

The four unrun `test_migrations_integration.py` checks—rerunnable core migrations and constraints, canonical deduplication/conflict exclusion, global conflict preservation, and Kafka topic partitions—are assigned to a **Phase 6 validation gate** on an isolated Compose project with free host ports. The Phase 5B report records exact test names and the opt-in command. Scheduling these checks does not begin Phase 6; an explicit owner specification and authorization are still required. Their outcomes remain unclaimed until they run.

## Final Phase 5B acceptance review — forecast eligibility changes the denominator

The final review made no algorithm or parameter change. It inspected the frozen Phase 5B result and reran 15 focused unit tests (all passed) plus the default Python suite (96 passed, 13 opt-in skips). The Phase 5B evaluation SHA-256 remained `be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa`; all 25 previously accepted Phase 3/4 evaluation hashes matched. The review report now separates eligible-case warning quality from total-case coverage. Of 120 synthetic cases, 64 were eligible, with 27 future tolerance crossings; 13 were predicted, 14 missed and none falsely warned. Precision was 100% on 13 warnings, recall 48.15% on eligible crossings, while 56/120 cases abstained. Reconstructing future values from the unchanged frozen seeds found 80 crossings across all cases, 53 in abstained histories. Forty-six of those had already breached tolerance at the last measurement and need a direct measurement response rather than a forecast. This distinction prevents a misleading claim that low pooled MAE establishes a reliable maintenance warning policy.

Rolling-origin error favored linear trend and fixed-alpha smoothing over last observation on eligible synthetic histories, but pooled method scores do not equal selected-policy warning performance. The selected policy missed 14/27 eligible crossings, and the reference cadence/engineering tolerance lack real-world validation. The acceptance recommendation is therefore **experimental, read-only advisory display only**. Forecast output is not consumed by the calibration scheduler, deterministic attribution or maintenance authorization path. The current UI calls it advisory only; the report records its experimental status. The unsuccessful retrospective change-point result is preserved: 18/60 clean cases alerted despite 120/120 injected shifts detected. It remains outside operational decisions; no final-set threshold tuning was done.

The review also corrected an earlier documentation error: the scheduler's once-per-day run key is UTC, while each alert records the factory-local date via the configured time zone. A reproducible metadata defect fixture quantified 1,500 production and 144 reference events, with 72 valid and 28 quarantined in its first 100 production events. Those controlled rates are test inputs, not estimates of real missingness. Station alias tests cover three variant names, a separate factory mapping, conflict/duplicate handling and ten audited decisions; schema tests cover six breaking changes. The live reconciliation fixture has six attempts with a duplicate, conflict, missing optional fields, a quarantined event and late arrival, leaving two canonical fixture measurements. Four older isolated Compose migration checks were not rerun in Phase 5B and should run on an isolated stack before an authorized Phase 6 acceptance. At the time of this review, Phase 5B was pending owner acceptance; the subsequent decision is recorded above. Phase 6 has not started.

## Phase 5B quality and forecasting findings — before owner acceptance

The owner explicitly authorized Phase 5B after accepting Phase 5. We preserved the accepted Phase 5 source archive as the regression baseline. At the end of implementation, SHA-256 checks matched all 25 Phase 3/4 evaluation files and all six accepted Phase 5 screenshots. The accepted statistical attribution and agent behavior were not retuned; Phase 6 remains unauthorized.

An early capability API query could not group by recipe because the frozen Phase 3 canonical view did not expose it. Changing that view would have risked altering accepted evidence. We added a separate recipe-aware `canonical_analysis_v2` view and kept the original untouched. The synthetic seed initially used an incorrect recipe key; a live warehouse check showed `R01`, so the demonstration engineering specification was corrected. The actual seeded W00728 process is statistically unstable; the API withholds Cp/Cpk rather than presenting a favorable index. This is an important practical outcome of keeping control and specification limits separate.

In the first forecasting diagnostic, some histories had already crossed tolerance at the last observed reading. Counting these as future warnings overstated predictive value. We added an explicit `observed_tolerance_breach` abstention, froze new seeds and criteria, then ran a fresh synthetic evaluation. Linear and smoothing forecasts reduced eligible-case error against a last-value baseline, but selected forecasts still missed 14 future crossings. The experimental change-point estimator achieved full synthetic shift detection with a 30% clean false-alert rate. We removed its operational API exposure and retained the negative diagnostic. No deep-learning model or threshold lowering was justified.

The identity registry deliberately avoids fuzzy matching: similar station names can refer to different physical equipment. Factory/vendor-scoped exact aliases, a human resolution path and an audit record resolve that risk at the cost of manual administration. V2 optional metadata can remain null without losing usable measurements, while missing identity/unit or invalid reference context quarantine. Live Kafka/Spark integration confirmed V1 compatibility and V2 acceptance/quarantine. The daily scheduler reuses the PostgreSQL worker, advisory lock and unique alert fingerprints rather than introducing Redis or a second queue. Its reference check was narrowed to the qualifying instrument/certificate pair after a live query showed that a reference reading somewhere else cannot verify an instrument.

Live reconciliation exposed a test assumption that the other factory had zero seeded records. The fixture was corrected to compare each factory against independent canonical queries instead of assuming emptiness. A startup rehearsal exposed Vite's default behavior of silently moving to port 5174 when 5173 was occupied, while the script still printed 5173. The start script now checks occupied API/web ports before launching and passes Vite `--strictPort`; the occupied-port guard was verified. Final validation: Python 96 passed/13 opt-in skips; Phase 5B live integration 4 passed; earlier-phase live regressions 11 passed; frontend checks and production build passed; Playwright 2 passed. Four older isolated Compose migration tests still require a separate test stack because they recreate volumes. All claims remain limited to the local synthetic MVP. At the time this finding was recorded, Phase 5B acceptance was for the owner to decide; that decision appears above.

## Phase authorization incident and safeguard

An earlier implementation began Phase 4 based on roadmap wording and a
conditional Phase 3 acceptance statement before the owner supplied the full
Phase 4 specification. That was premature. The owner subsequently provided
the complete Phase 4 scope and explicitly authorized its implementation.
`AGENTS.md` now requires the owner's explicit phase scope or authorization;
roadmap and acceptance tables are never permission to begin a future phase.
That request authorized completion of Phase 4 and explicitly forbade
beginning Phase 5. Owner acceptance was still pending when this entry was
written; the later decision is recorded below.

## Local-first model decision

The owner chose local inference as the default for the synthetic MVP because
factory data confidentiality, offline operation and predictable costs matter.
Ollama at loopback with Qwen3 14B is authorized. OpenAI-compatible and
Anthropic adapters remain optional and were not called with paid credentials.
The Ollama endpoint validator permits only loopback or
`host.docker.internal:11434/api/chat`; public addresses are rejected.

## Development integration findings

- The available Qwen3 14B GGUF model is Q4_K_M, digest
  `bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8`.
  Native tool calling and strict JSON output each worked in direct probes.
  Combining `tools` and Ollama `format` schema in one request suppressed a
  tool call in a development probe. The adapter now offers tools during
  selection rounds and requests schema-constrained JSON only for final
  output. The server reported GPU model allocation; device memory was sampled
  during development and final runs.
- Qwen sometimes fabricated scoped tool parameters even though the tool
  schema required `{}`. The controller checks every call server-side and
  returns a bounded validation error to the model. It never accepts a
  model-supplied factory, instrument, SQL query, path or command.
- Qwen initially treated `no_drift_signal` as drift evidence in a clean
  development case. The report validator now checks cited fact codes against
  proposed causes, including certified-reference corroboration for instrument
  causes. Rejected leading hypotheses can be corrected once; unsupported
  secondary hypotheses and maintenance proposals are removed and counted.
  The application explicitly marks any certificate ID that it adds to a
  model citation, so model citation validity is not overstated.
- The fixed-summary method receives all ten precomputed validated tool
  summaries. The tool-calling method can choose from the same ten tools.
  Both use the same report schema and validator. The fixed summary receives
  more evidence by default; the tool method may save tokens by selecting
  fewer tools. This is an inherent coverage versus context trade-off.
- Five development incidents completed for both methods in 72.91 seconds.
  The estimated 162-case runtime was 39.4 minutes, or 79 minutes with a 2x
  margin, below the owner's two-hour checkpoint. Predictions were inspected
  only on development cases. Some bias and combined-fault cases were
  misclassified as drift, so tool calling was not presumed superior.
- A pilot resume exposed a JSON tuple/list manifest comparison bug. The
  initial partial final attempt was interrupted and retained as diagnostic.
  The evaluator was corrected, then a new development pilot verified that
  `--resume` did not duplicate completed case-method records. The final run
  uses a fresh output directory and source hash.

## Trust and evaluation boundaries

Statistical tools calculate numerical results deterministically. The model
receives operational snapshots without injected cause labels, exact fault
parameters or latent product quality. Tool results are scoped, timestamped
data; prompt text cannot grant a tool, expand scope or approve maintenance.
Accepted reports contain only validated cause/action/check codes, evidence
references and an application-written incident summary. Maintenance changes
require a human role and audited idempotent API transaction. Final truth
remains in the evaluator and is used only after decisions are recorded.

The existing Phase 4 final seeds and statistical scoring are frozen.
`PHASE4_LOCAL_FREEZE.md` and each run manifest record model and code hashes.
Failures are retained as case records and count as abstentions. A valid
evidence ID proves catalog membership, not causation. These synthetic
incidents do not establish real factory accuracy, calibration validity or
deployment readiness.

## Final local model finding

The frozen 162-case run finished in 37 minutes 10 seconds with 486/486
case-method results. The prior A baseline reproduced exactly at 77/162
(47.53%) accuracy and 94/162 (58.02%) abstention. B and C each scored
40/162 (24.69%) accuracy and 101/162 (62.35%) abstention. They predicted
identical labels on every case and lost 37 correct baseline cases without
gaining any. C selected only drift, certification and instrument-history
tools in all 162 cases, omitting batch, environment, operator and matched-part
evidence. B received all ten evidence summaries yet also never predicted
those fault classes. The regression therefore cannot be explained solely by
tool availability. It is a model evidence-use and attribution failure in
this frozen setup. Tool calling halved input-token use and lowered latency,
but delivered no accuracy gain.

Each model method had seven output-validation failures and 115 completed
but incorrect investigations. There were no final provider outages, tool-call
failures or output truncations. Accepted citation IDs were valid, but many
unsupported hypotheses or actions were rejected or pruned before acceptance.
An actual one-second Ollama HTTP probe raised `TimeoutError` in 1.04 seconds,
after which the server health endpoint remained responsive. The workflow's
90-second deadline is checked between model calls rather than enforced as a
single hard deadline; individual requests have a 90-second HTTP timeout.
This boundary is documented rather than disguised as a strict cancellation
guarantee. The implementation is ready for owner review, but the local model
method should not be claimed as a root-cause accuracy improvement or advance
the project to Phase 5.

## Phase 4 hybrid remediation and acceptance distinction

The owner requested a case-level diagnosis before a hybrid design. The old
Qwen methods lost 37 cases that the deterministic baseline got right:
7 noise cases were rejected by semantic evidence validation, while 9 batch,
7 environmental, 9 operator and 5 combined cases were misclassified. The
tool agent executed its requested calls but selected only the same three
reference/metadata tools in all 162 cases. The fixed-summary model had the
other evidence and still ignored it. Raw responses differed, so matching
final predictions were not a silent fallback.

The new hybrid makes deterministic attribution immutable and limits the LLM
to evidence annotations, missing-information claims, verification tests and
human-review maintenance proposals. A rejected annotation is explicitly
labeled and retains the deterministic report. This preserves abstention and
the previous provider-neutral interface. The first development draft
suggested irrelevant checks and falsely claimed certificates were missing;
server-side policy bounds and clearer prompts were added using development
cases only. Four of 162 fresh final model outputs still omitted required
citations and fell back. These failures were counted.

The hybrid freeze was recorded before using new seeds 9101/9209/9307.
Deterministic and hybrid classification both scored 67/162 (41.36%) with
98/162 abstentions. The hybrid improved the old generic report's
truth-proxy verification-test exact-set rate from 72/162 to 98/162, while
preserving 100% valid evidence IDs. The predeclared synthetic reporting gate
passed, and software safety/integrity tests passed. This is **system-level**
reporting improvement, not demonstrated LLM reasoning gain: the prompt
supplied the deterministic permitted-test set, the application wrote the
factual explanation templates, and a post-final exploratory deterministic
policy-only report reached 99/162 exact matches without inference. The LLM
adds latency, token use and 4/162 rejected annotations. Software
implementation can pass its gate while experimental model value remains
unproven. Neither result authorized Phase 5. Owner review was still pending
when this finding was recorded; the subsequent acceptance is below.

## Owner acceptance and failed AI-improvement hypothesis

The owner explicitly accepted Phase 4 for the **synthetic MVP**. This is an
acceptance of the local-first architecture, bounded investigation workflow,
validated fallback, human-controlled maintenance and honest evaluation
record. It is not acceptance of an independent LLM accuracy or
recommendation improvement, a production deployment, or real-world
metrological performance. No Phase 5 implementation is authorized until the
owner provides its specification.

The original AI-improvement hypothesis failed as a genuine engineering
result: both Qwen3 14B approaches scored 40/162 (24.69%) root-cause accuracy
against 77/162 (47.53%) for deterministic attribution. Native tool calls
worked, yet the tool agent repeatedly chose only three evidence types; the
fixed-summary model had all ten and still ignored decisive noninstrument
signals. The hybrid prevented an accuracy regression by locking the
deterministic cause, but matching that cause is an architectural guarantee,
not an LLM accuracy improvement. Four invalid annotations on the fresh
holdout required explicit fallback.

The hybrid improved a synthetic verification-test proxy over the older
generic report, but the prompt supplied the deterministic permitted-test
sets and the application generated explanation sentences from evidence IDs.
The [separate exploratory policy diagnostic](PHASE4_EXPLORATORY_POLICY.md)
was computed **after** the frozen final evaluation; it reached 99/162 exact
matches versus 98/162 for the hybrid on that inspected set. It was neither
frozen nor independently validated. Its role is to test whether the reported
system gain can reasonably be attributed to the LLM. Current evidence does
not support that attribution. Preserve this negative finding, the original
A/B/C artifacts, the fresh hybrid artifacts and the exploratory caveat in
future reports. Do not tune the model against either inspected final set.

## Phase 5 dashboard integration

The owner explicitly authorized Phase 5 after accepting Phase 4; that is the scope of this work. The earlier premature phase implementation incident and its authorization safeguard remain recorded above. Phase 6 is not authorized by the roadmap or this report.

The existing PostgreSQL schema had the operational records required by the UI but the local database did not yet contain them. An idempotent seed from **operational** Phase 3 warehouse decisions supplies a synthetic demonstration without importing hidden labels. The warehouse uses factory codes while PostgreSQL uses UUIDs, so Phase 4 evidence retrieval needed an explicit UUID-to-code lookup and UTC timestamp serialization correction. This compatibility change was regression tested; the prior Phase 4 results were not recomputed or replaced.

Investigations can take local inference time, so the API enqueues them in PostgreSQL and a separate worker executes them with row locking, leases, a retry ledger and atomic report/audit commits. The existing database was sufficient; adding Redis/Celery would have created another operating dependency without a demonstrated need. Approval remains the Phase 4 server-controlled human action. The UI shows unavailable pipeline counters honestly, and no Phase 5 display of model explanations is evidence of independent model accuracy gain.

Final Phase 5 checks: full Python regression 81 passed and 9 opt-in skips; selected live Phase 3, Phase 4 and Phase 5/API checks 11 passed; frontend type check, lint, component test and production build passed; Playwright browser workflow 1 passed. Six implemented views were captured from the running local application. The opted-out destructive Phase 2 restart and Kafka/Spark reference ingestion checks were not run against the active demo stack. These results support synthetic MVP software review, not production certification.

## Phase 5 owner acceptance and preservation

The owner accepted Phase 5 for the synthetic MVP based on the reported implementation and validation. Phase 5B has no authorized specification yet. This acceptance is a software milestone, not validation of real factory measurements, independent LLM improvement or production security. No statistical or AI algorithm was changed during the acceptance record update.

The default Python suite skipped nine opt-in infrastructure tests. Three (Phase 3 warehouse, Phase 4 workflow and Phase 5 dashboard) were run separately and passed within the 11-check live validation. Four isolated migration/Compose tests were deferred because their setup tears down test volumes and requires free host ports; the Phase 2 fault-recovery test intentionally disrupts the stack; the reference ingestion test needs Kafka/Spark/ClickHouse. `PHASE5_REPORT.md` names each and states when to run it. A source-only archive and SHA-256 manifest preserve the accepted implementation, screenshots and hashes of existing Phase 3/4 evaluation artifacts without copying secrets or hidden truth.

## Phase 6 performance and reliability measurements — owner review pending

The owner authorized the additional Phase 5B benchmarks and the remaining Phase 6 scale/reliability evaluation after accepting Phase 5B. The supplemental Phase 5B runs are complete and preserved; their data-quality, calibration, forecasting, reconciliation and capability results were not rerun for this scope. Four isolated Compose migration checks passed in that gate. Neither the authorization nor the checks imply broader Phase 6 acceptance or Phase 7 authorization.

The 100K and 1M source cohorts reconciled exactly through SQLite, Kafka and ClickHouse, with no invalid attempts, but all events were flagged as late arrivals because their device timestamps were historical. The staged 1M pipeline took 2,649.04 seconds, only 377.49 measurements/s end to end, and minimum sampled host free memory fell to 1.835 GiB. The predeclared 10M stretch gate failed its under-30-minute condition, so no 10M result was invented. The collector, publisher and Spark timings are separated in `PHASE6_REPORT.md`; this sequential benchmark is not an overlapped production-capacity estimate.

The as-deployed PostgreSQL/ClickHouse read comparison had mixed results: ClickHouse was faster for the 1M factory grouping, while the dedicated indexed PostgreSQL table was faster for the other tested counts/filters. Different table widths and layout prevent a universal engine claim. The API behaved worse after 1M ingest: 60 read-only calls at concurrency 16 yielded p95 15.895 seconds and only 3.63 requests/s, though all returned 200. Twelve ingestion-health route calls averaged 14.665 seconds, exposing repeated multi-query warehouse work as a bottleneck. No dashboard query was altered on this evidence alone.

The frozen Spark 1,000-offset setting caused 102 microbatches on 100K; an isolated 10,000-offset topic replay reduced this to 11 microbatches and 52.141 seconds versus 133.163 seconds, with exact warehouse reconciliation. This is a 2.554× synthetic Spark-stage speedup, not a reason to deploy the larger cap before memory, fault replay and latency trade-offs are validated. The initial optimization wrapper had a relative-log-path bookkeeping error **after Spark succeeded**; both that failed attempt and the successful corrected run are preserved. The real Kafka outage wrapper encountered the same post-success path error. Rather than repeat the service outage, a separate read-only reconciliation confirmed the one pending edge record became one valid warehouse measurement. Benchmark wrapper bugs were corrected; no accepted pipeline behavior changed.

The real Phase 2 fault test passed on a new output path without overwriting its original result: seven physical duplicate attempt rows coexisted with correct canonical, quarantine and conflict counts. A real ClickHouse stop produced a failed Spark run and a successful replay. The local Ollama/Qwen3 14B timing run showed 13.02-second cold and about 3.2-second warm calls at a 256-token cap, but two of three prompts produced little or no visible answer. This is an unfavorable completion result, not an LLM accuracy evaluation. The old Phase 4 and Phase 5B model findings remain unchanged.

### Confirmed investigation worker outage — reserved for Phase 7 independent review

During the earlier isolated Compose migration window, stopping the main PostgreSQL stack caused the separate investigation worker to exit. One browser investigation timed out until manual worker restart. That original process did not have redirected stdout/stderr, so its original exception cannot be asserted. The queued job `629b4bdb-7d4b-477d-b907-ed8d066995a3` survived in PostgreSQL and later succeeded in one attempt and one agent run. The original outage has no reliable pre-failure snapshot of in-progress jobs.

On 25 December at 22:59 UTC, a controlled test started a logged worker, stopped PostgreSQL with no queued or running jobs, and observed the worker exit code 1 after 4.257 seconds. `data/phase6/worker_postgres_outage_worker_failure.log` captures the exact traceback: `psycopg.OperationalError`, TCP connection refused at `127.0.0.1:5432`, raised by `Repository._connect()` called from `claim()` at `services/api/jobs.py:220`. The scheduler scan catches errors; the polling `claim()` call does not. Before/after ledgers stayed at 14 succeeded / 1 failed jobs, 17 attempts, 14 agent runs and zero duplicate-run job IDs. Thus no pending job was present in this reproduction, no in-progress job was interrupted there, and no lost or duplicated job was observed; the original in-progress state remains unknown. The earlier queued job directly demonstrates preservation for that one case only.

PostgreSQL became queryable 1.355 seconds after `docker compose start postgres`, and a manually launched worker remained alive; API readiness returned 200. The current setup does not automatically respawn a worker after database restoration. Manual recovery is to restore PostgreSQL, verify API readiness, start the worker, and inspect queued/running leases, attempts and agent runs before retrying work. Phase 7 should independently evaluate worker supervision, bounded retry around `claim()`, liveness monitoring and in-progress lease recovery. **No speculative fix was implemented.**

The full Python regression finished 96 passed / 13 opt-in skips. The opt-in Phase 2 fault test and reference ingestion check each passed. Preserve the accepted source archive, 25 Phase 3/4 evaluation hashes, six screenshot hashes, Phase 5B final/development hashes, all supplemental benchmark hashes, and new Phase 6 artifacts in `PHASE6_INTEGRITY.json`. The performance observations are local synthetic evidence, not manufacturing validation or an owner acceptance decision.

## Phase 7B remediation — pending owner review

The accepted Phase 7A audit commit `5ad2df9a34e16027a9acd7e4bb654c4bcbfe7892` is the starting point. Phase 7B changes remain uncommitted for owner review. The operational attribution authority is the deterministic worker over validated `ToolGateway` evidence; the Phase 3 method supplies historical dashboard seed labels but is not the live investigation path. Frozen Phase 4 results (47.53% and 41.36%) used earlier tool code, so neither describes the exact current workflow. A fresh 162-case synthetic evaluation executed the actual queued, persisted workflow: 67/162 correct (41.36%), 64/162 classified (39.51% coverage), 98/162 abstentions, and 6/18 instrument-drift recall. The matching 41.36% historical number is coincidental. No ground-truth label entered the worker.

The Phase 6 ingestion-health benchmark had counted 12 HTTP 200 unavailable payloads at concurrency 16 as successful. The original result is preserved with a dated erratum. A new functional-response harness and candidate-first query with aligned 15-second cache key produced 60/60 functional responses on an isolated direct-load 1M canonical-measurement warehouse at concurrency 16. The fresh-process mixed-route p95 was 1,298.607 ms; warm-cache timings are reported separately. This does not measure Kafka/Spark ingestion throughput or directly compare with the original Phase 6 workload.

An automatic anomaly scan now uses the existing Individuals control chart to create inconclusive review reports. It produced 2/18 clean-case anomaly reports (11.11% false-alert rate) on the synthetic final cases; no parameter was tuned against that result. Isolated Spark, worker outage, calibration and measurement-to-approved-action checks passed, but active-work/result-persistence outages and repeated lease losses still need fault tests. The collector-time hash conflict (M5) remains a data-integrity release blocker requiring a versioned canonical identity migration. Long-window Cp/Cpk stability (M9), gauge/agreement truncation (M8), and multiple scoped API checks also remain open. Full details and proposed gates are in `PHASE7_REMEDIATION.md`.

All 25 accepted Phase 3/4 hashes, 39 Phase 6 hashes and the original Phase 5 source archive hash matched; no frozen artifact was edited. Four accepted Git commits contain the author's personal email, and two frozen Phase 6 result files contain local paths. `PUBLICATION_PRIVACY_REVIEW.md` proposes an owner-approved sanitized publication lineage and GitHub noreply identity for future commits; no history was rewritten, license applied or remote created. Phase 7B is not owner-accepted, and Phase 8 is not authorized.

## Phase 7B.2 targeted remediation — pending owner review

The M5 conflict root cause was the use of raw/normalized hashes that changed when a lost edge outbox caused a new collector timestamp for the same physical source row. We wrote the identity design before implementation, then added a versioned material tuple over the append-only ClickHouse ledger and switched operational readers as one set. The old views and frozen artifacts remain. Real isolated Kafka/Spark replay preserved 14 attempts, admitted three canonical IDs, detected four genuine conflict groups and correctly admitted two time-only recollections. A corrected direct-load fixture held 1,000,000 canonical IDs and 723,565 identical-material deliveries without conflicts.

The old Phase 7B million-ID **direct-load fixture itself was materially inconsistent**: duplicate IDs reused hashes while deriving device time from a different modulus. The new strict view correctly excludes those IDs. We did not mutate or reinterpret the original benchmark as a comparable v2 workload; a separate corrected fixture was used for API latency and reconciliation. This is a benchmark-design finding as well as an identity regression guard.

Active worker fault tests stopped the isolated PostgreSQL server after evidence snapshot and before result commit. Both recovered after restart in about 5.8 seconds with one persisted run. Supervised process termination, competing claims, stale lease completion, repeated lease exhaustion and an injected lost commit reply were tested separately. We initially killed only the Windows virtualenv launcher, leaving an isolated child worker that consumed later test jobs. The harness now terminates the isolated process tree, and final results have no orphan test worker. A simulated lost reply is labeled separately from an actual database interruption. These tests support local recovery claims, not exactly-once computation.

The frozen scanner result remains 69/126 known-fault, 2/18 clean and 15/18 ambiguous cases flagged. We added bounded-cohort regressions and dashboard language that makes scan gaps visible, without tuning the statistical rules. Capability, gauge and matched-part endpoints now withhold results on oversized or temporally incompatible cohorts; these guards require domain validation before factory use. The fail–pass–fail calibration regression passed, including metric-specific resolution and concurrent scans. The initial harness query counted an older alert for a different metric; the corrected test scopes by metric.

The corrected million-ID fixture reconciled 1,723,565 attempts and 1,000,000 canonical measurements with API output. A fresh API process returned 60/60 functional mixed-route responses at concurrency 16, p95 1,315.527 ms; warm results are separate. Full Python suite: 111 passed/13 opt-in skipped; four isolated Compose migration tests, all ten ordered PostgreSQL migrations, frontend checks and isolated browser workflow passed. The additive ClickHouse migration reran twice successfully with four views present. A default migration test attempt collided with occupied host ports; a port-free override passed without touching demo volumes. The default Vite build loader hit `EPERM` through the ignored read-only backup junction; `--configLoader runner` passed. Frozen checks: 25/25 Phase 3/4, 39/39 Phase 6, 6/6 supplemental Phase 5B and original Phase 5 source archive match. Full evidence and limits are in [PHASE7B2_REPORT.md](PHASE7B2_REPORT.md). Neither Phase 7B nor Phase 7B.2 is owner-accepted; no commit, remote or Phase 8 work was made.

## Final corrections after Phase 7C — pending owner review

Independent verification recommended acceptance subject to minor corrections, which the owner authorized. A ClickHouse outage surfaced as HTTP 500 on five instrument endpoints because `urllib`'s `URLError` is an `OSError`, not a `ConnectionError`. The warehouse client now raises one `WarehouseUnavailable` error for refused connections, timeouts, truncated responses and overload, which the API already maps to 503. Rejected queries keep raising `HTTPError` and stay 500.

The scanner deliberately aborts above 500 candidate cohorts, but only the worker log showed it. PostgreSQL migration 011 adds a single-row outcome table that the overview reads. The scanner's cap, selection and statistics are unchanged.

The Phase 3 warehouse test wrote fixture rows to the demo warehouse and treated a hash-only difference as a conflict. It now uses a throwaway container and a genuinely changed value. New identity tests were checked against two deliberately broken copies of migration 005, one without the measured value and one including collection time. Both were detected.

## Phase 7B, 7B.2 and 7C accepted — 2026-12-26

The owner accepted all three phases, including the seven final corrections, for a synthetic, local-first engineering portfolio project, not commercial production deployment. This entry supersedes the "pending owner review" headings above, which are kept as the record at the time. The accepted decisions, remaining limitations and claims not to make are in [PHASE7C_VERIFICATION.md](PHASE7C_VERIFICATION.md#owner-acceptance).

Final results: 170 Python tests passed and 19 opt-in tests were skipped by default. Of those 19, 12 passed separately in isolation and seven that depend on the demo environment were not rerun. Frontend type check, lint, two tests and the build passed. Frozen hashes matched: 25/25 Phase 3/4, 39/39 Phase 6, 9/9 Phase 7B.2 and the Phase 5 source archive. No live LLM job or hosted GitHub Actions run was part of the final verification, and the browser, worker-fault and million-reading checks were not repeated after the final corrections.

Unfavorable results stand: 41.36% overall attribution accuracy with 60.49% abstention, 6/18 instrument-drift recall, and reports on 2/18 clean cases. Application development is frozen unless a confirmed release-blocking defect is found. Phase 8 and publication are not authorized.

## Phase 8 release preparation — pending owner review

The owner explicitly authorized release preparation from `ad11451` and separately approved a narrow confirmed agreement correction. In an isolated one-instrument release screenshot, the analytics UI selected the instrument itself because a serial without `-PRIMARY` was unchanged by the string replacement used to derive the default peer. The agreement API did not reject identical canonical IDs, yielding 60 self-pairs, zero difference and Pearson r=1. The frontend now filters by distinct canonical IDs in the same factory; the endpoint returns `insufficient_peer` for identical IDs. Existing valid-pair statistics and matching rules are unchanged. Backend tests cover self-comparison, distinct valid pairs and distant-pair exclusion; component tests cover single non-PRIMARY, valid peer and other-factory-only cases. An isolated browser run confirms the corrected insufficient-evidence state and regenerated all six actual screenshots. Full clean-copy Python suite: 172 passed, 19 skipped; frontend typecheck/lint/five tests/build and the browser run passed. The previously frozen statistical and agent evaluations use different code paths, so their artifacts and metrics were preserved. Prior dashboard agreement displays are historical and cannot be used as proof of independent station agreement without checking IDs.

The small demo confirmed 120 offline buffered and replayed readings, 122 warehouse attempts, one invalid warehouse attempt, 120 canonical readings, a scheduled one-cohort scan, one inconclusive report with eight evidence IDs, a persisted deterministic investigation, explicit local-model-outage fallback, one idempotent maintenance proposal, role rejection and human approval. The worker generated the review; no anomaly report was pre-seeded. This is a controlled synthetic fixture, not a production throughput or reliability result.

Release privacy review found four path-bearing Phase 6 JSON files and 14 currently path-bearing documents. A separate uncommitted derivative redacts local paths while retaining numerical JSON values and records both hashes. Five genuine historical source trees were exported and scanned as candidate publication stages. Gitleaks hits were an empty example API-key field, a synthetic test token and integrity digests after manual review; a literal Git-history scan remains pending because no public history may be committed before owner acceptance. The private five commits still contain a personal email and remain private. No license, remote, commit or publication action was taken. The recommended license for owner review is Apache-2.0, subject to ownership and third-party obligations. See [Phase 8 report](PHASE8_REPORT.md).

## Phase 8 accepted; Phase 8B authorized

The owner accepted the approved matched-part correction and Phase 8 validation, including 172 passing Python tests and five passing frontend component tests. The owner authorized the private Phase 8 milestone commit and publication of a **separate sanitized** GitHub repository, gated on whole-history privacy and secret checks. The owner selected MIT for the project source. The checked-in ownership and direct-dependency review found no known conflict for a source-only release; Psycopg remains LGPL-3.0-only as an independently installed dependency and future binary redistribution would need a separate notices review. The historical Apache-2.0 recommendation above remains as the prior review record. No statistical or model tuning accompanies the release.

## Phase 8B publication and hosted validation — 2026-12-26

The separate sanitized public repository was published under MIT with release tag `v1.0.0`. Both jobs in [GitHub Actions run 52005666025](https://github.com/Zayd-AG/OpticLens/actions/runs/52005666025) passed. Hosted Python checks reported 172 passed, four skipped and 15 deselected; the Compose migration job reported four passed, and the frontend job ran five passing tests with type checking, linting and build. The local Phase 8 result remains 172 Python tests passed, 19 skipped and five frontend tests passed. The historical Phase 7C result remains 170 Python tests passed. The private canonical repository, original backup and frozen evaluation artifacts were preserved. This entry updates publication status without changing the phase-specific historical reports.
