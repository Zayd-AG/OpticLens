# OptiTrace evaluation protocol

## Phase 5B evaluation record

The Phase 3/4 frozen case sets and scoring remain unchanged. `data/phase5b/fresh_evaluation.json` is an inspected development diagnostic; it revealed that an already observed reference tolerance breach had been conflated with a future forecast crossing. The code now abstains with `observed_tolerance_breach`. The revised protocol, seeds, methods, selection threshold and report metrics were written to `PHASE5B_FREEZE.md` before `data/phase5b/fresh_evaluation_v2.json` was generated. The latter is the fresh synthetic Phase 5B result, not a real factory validation or an independent external dataset. It includes every individual case. `PHASE5B_REPORT.md` reports errors by horizon, crossing outcomes, abstentions, and the unfavorable change-point clean false-alert rate. No final-set tuning followed the run.

This is a prospective protocol, not a result report. Publish measured numbers only after running the named workload and saving raw outputs. Use seeded synthetic data with a separate truth file inaccessible to ingestion, analytics, and the investigation agent. Initial scale is 1 million measurements, 80 instruments, 3 factories; 10 million is a separate stretch run. Record exact event counts per scenario because an instrument's activity and reference cadence determine statistical power.

## Reproducible workload

The simulator emits a manifest containing seed, generator commit, contract version, instrument-to-factory map, metric/recipe/spec revisions, time span, distribution parameters, sampling schedules, outage intervals, fault injections, and SHA-256 hashes of event files and hidden truth. Run at least three seeds for statistical estimates; keep a fixed primary seed for regression. Generate event order separately from measurement time so offline bursts and late delivery are reproducible. Preserve each raw event byte string for retry tests.

Scenarios are mutually named and can overlap deliberately: clean operation; abrupt instrument offset; gradual instrument drift; increased instrument noise; isolated product defect; lot-wide process shift; recipe change; reference artefact problem; device clock skew; missing reference sessions; edge outage and backlog; Kafka/Spark replay; ID conflict; malformed/out-of-range/unit mismatch. Include hard negatives: a product shift measured by one instrument, an instrument drift coincident with a true product defect, and healthy peers with different product mix. Ground truth includes start/end and affected entities, but not data visible to detection.

For the primary run, use a declared proportion of clean, instrument, product, and process cases and publish that proportion. No one scenario should dominate the headline metric. Generate realistic within-session correlation, quantization, measurement uncertainty, reference cadence, and missingness; document their values. Vary drift size relative to noise and tolerance, because detection near the decision threshold is the informative case. Avoid tuning thresholds on the evaluation seeds: use separate development seeds and freeze config before final runs.

## Correctness and recovery measures

Reconcile at each boundary by event ID, not just total rows:

| Measure | Definition / desired gate |
| --- | --- |
| Accepted edge events | Unique committed `(measurement_id, payload_hash)` pairs; equals simulator handoff successes |
| Transport gap | Edge accepted IDs absent from Kafka after drain; target zero when no retention/disk failure is injected |
| Warehouse gap | Kafka raw offsets absent from ClickHouse attempt ledger after drain; target zero within retained replay window |
| Canonical cardinality | One row per nonconflicting valid ID at the selected validation version, independent of replay count |
| Conflict detection | Every injected same-ID/different-byte pair appears in quality report and is absent from statistics |
| Invalid retention | Every malformed or invalid Kafka offset has a reasoned ledger attempt; no invalid sample in canonical analytics |
| Workflow audit | Each successful state change has exactly one committed audit entry; rejected/concurrent edits have none |

The clean run acceptance criterion is exact ID reconciliation after all queues drain. Fault scenarios must produce the specified visible loss/error state if the injected failure makes recovery impossible. Do not claim zero loss across disk failure, expired Kafka retention without archive, or device transmission before SQLite commit. Test replay at the two edge crash boundaries and both sides of a Spark sink commit. Verify late valid data changes the relevant report version and retains the prior report.

## Statistical measures

Define an evaluation case as an entity/time-window decision, not each sample; otherwise dense sampling inflates apparent accuracy. Use a fixed case table before scoring. Report confusion matrix for `no_signal`, `instrument_suspected`, `product_suspected`, `process_suspected`, and `inconclusive`. Report instrument-drift sensitivity by effect size and time-to-detect, product-defect recall, precision of each attributed class, false-alarm rate per clean instrument-day, inconclusive rate, and coverage of bootstrap intervals. Show 95% uncertainty intervals across independent generated runs or block resamples, with the resampling unit stated. Do not hide inconclusive outcomes by excluding them from denominators.

Acceptance thresholds are provisional engineering gates to be validated against the declared simulator, not claims about real-world accuracy:

- Zero product-suspected classifications based solely on one unverified instrument in the hard-negative case.
- Zero instrument-suspected classifications without valid independent reference evidence in the test fixtures.
- No more than 5% false attributed alerts among clean instrument-day cases in the primary synthetic protocol; publish the observed denominator and interval.
- At least 80% detection of injected persistent instrument shifts whose magnitude is at least twice the combined uncertainty and that meet reference sample requirements; report delay distribution.
- At least 80% correct product-suspected classification for out-of-spec products with two independent healthy remeasurements; report failures and effect sizes.
- Deterministic rerun with identical input, baseline, and config yields identical classification, evidence set, and numeric results within a stated floating-point tolerance.

If a gate fails, retain the result and revise the method on development seeds; rerun final seeds with a new version. Report sensitivity to missing references, changed product mix, serial correlation, artefact bias, and distribution tails. Explicitly distinguish a statistical flag from a metrological decision about conformance. No synthetic benchmark establishes performance on real factory data.

## Performance methodology

Measure on the stated Windows host using WSL2 and Docker. Capture CPU model, RAM, WSL2 memory limit, disk type/free space, Docker version, container image digests, Python/JVM versions, Compose config, Kafka partitions, Spark microbatch/checkpoint settings, ClickHouse table/index versions, and whether GPU is idle or used for optional model tests. Record start/end timestamps, simulator seed/manifest hash, warm/cold state, and command lines. Run 1 million first; attempt 10 million only after 1 million correctness gates pass and disk budget is available.

Measure separately:

- Edge sustained ingest rate, SQLite commit latency p50/p95/p99, outage backlog age/bytes, and drain time after reconnect.
- Kafka producer acknowledgement latency, broker disk usage, consumer lag and time to drain.
- Spark input/output rows per microbatch, processing latency, checkpoint recovery time, invalid rate, and peak memory.
- ClickHouse raw insert rate, storage bytes, canonical query latency p50/p95/p99 for fixed 1-hour/1-day/31-day queries, and conflict-query cost.
- API latency p50/p95/p99 for list, trend, report, and workflow endpoints at a declared local concurrency; response freshness and error rate.
- Statistical run wall time, peak memory, query count, and report reproducibility.
- Optional agent tool-call count, latency, provider/model identity, validation failures, and token/cost only when a provider actually exposes them. The agent is excluded from core ingestion throughput.

Use a warm-up followed by at least three measured repetitions for steady-state operations; report median and spread, plus cold-start separately. Limit load generation so it does not silently contend with services on the same host, or disclose that contention. Give per-service resource caps and observe OOM/restarts. A headline throughput number must include duration, input size, and whether reconciliation completed. Do not extrapolate 10 million performance from 1 million.

## Artifacts and reporting

Store a run directory outside version control with manifest, exact config, commands, environment inventory, seed/truth hash, per-stage ID reconciliation, query plans for expensive canonical reads, raw timing samples, statistical case-level outputs, confusion matrices, failures, and a short interpretation. Check in a small anonymized summary only after verifying numbers against artifacts. CI runs small correctness fixtures; it does not certify scale. Any result reported in the README must link to the run manifest and state its limits.

## Review checklist before implementation

- Confirm that the device adapter can supply durable identity before acknowledgement; otherwise weaken the no-loss boundary explicitly.
- Verify ClickHouse decimal range/scale, nullable-key DDL, raw-byte storage, and canonical query semantics with migrations and fixtures.
- Confirm Spark checkpoint location survives container recreation and that revalidation pins a version.
- Decide the operational raw archive and restoration path before claiming recovery beyond Kafka retention.
- Freeze statistical cohorts, minimum independent sessions, multiple-test family, and practical thresholds before final evaluation.
- Keep product specification revisions and reference certificate intervals effective-dated.
- Size SQLite, Kafka, ClickHouse, PostgreSQL, and WSL2 volumes before the 1 million run.
- Keep the LLM optional, read-only, and unable to authoritatively change quality or maintenance state.

These are unresolved implementation checks, not completed validation.

## Phase 3 remediation evaluation record

The original Phase 3 result is preserved and reclassified as development
evidence after its 38 drift errors were inspected. Development, parameter
tuning, and untouched final seeds are disjoint and listed in
[PHASE3_FREEZE.md](PHASE3_FREEZE.md), which was written before the final run.
The final result compares original, improved without references and improved
with references on the same synthetic cases. It includes full confusion
matrices, precision/recall, clean attributed false-alert rates, abstentions,
detection delay censoring and strata by magnitude and reference cadence.
See [PHASE3_REMEDIATION.md](PHASE3_REMEDIATION.md). Passing the provisional
observable-drift gate in these synthetic cases does not satisfy the broader
primary protocol above: warehouse-derived cohorts, temporal/report versioning,
session-block uncertainty intervals and robust tail/autocorrelation checks
are still required before claiming Phase 3 fully accepted.

## Final synthetic Phase 3 acceptance and Phase 4 workflow check

The final Phase 3 review is recorded in [PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md).
It completed a direct ClickHouse ledger load and canonical warehouse cohort
read for 421,174 observations across 2,187 cases, with zero per-case
prediction mismatches against the frozen direct evaluation. The 80% eligible
drift gate passed at 46/50 (92%), while all-case drift recall stayed 70/243
(28.81%) and clean attributed false alerts 3/243 (1.23%). The broader
session-block, tail/serial-correlation and real-world validation gaps remain.
Phase 4 workflow verification is in [PHASE4_PROGRESS.md](PHASE4_PROGRESS.md).

The full Phase 4 specification was supplied later. Frozen development/final
splits, actual deterministic metrics and the unrun model columns are in
[PHASE4_FREEZE.md](PHASE4_FREEZE.md) and [PHASE4_REPORT.md](PHASE4_REPORT.md).
Mocked adapter tests verify behavior but are not model-performance results.

## Authorized Phase 4 local-model result

The owner later authorized local Qwen3 14B inference through loopback Ollama,
with no paid API use. The initial Phase 4 freeze and its prior deterministic
and mocked results remain preserved. The additive
[local evaluation manifest](PHASE4_LOCAL_FREEZE.md) pins the model digest,
provider settings, source hashes and fair evidence-access decision before the
restarted 162-case run. The evaluator recomputed the original deterministic
baseline on the same final cases before B/C inference and verified its
confusion matrix against the saved baseline. Case-level attempts, reports,
provider transcripts and a full three-method confusion-matrix summary are
under `data/phase4/final_local_qwen3_14b_v2/`. The partial first attempt is
retained separately as a diagnostic, with no final-score tuning.

The actual result is negative: A remained 47.53% accurate with 58.02%
abstention; both B and C scored 24.69% with 62.35% abstention and identical
predictions. Each model method had seven output-validation failures. C used
fewer tokens and less time but did not improve classification. See
[PHASE4_REPORT.md](PHASE4_REPORT.md) for per-class precision/recall,
coverage, completion, latency, evidence validity, tool selection, hardware
and limitations. This is synthetic evaluation, not manufacturing validation.

## Phase 4 remediation and fresh hybrid holdout

The inspected 162-case local result was used only as diagnostic evidence for
the revised architecture. [PHASE4_HYBRID_FREEZE.md](PHASE4_HYBRID_FREEZE.md)
sets disjoint final seeds 9101/9209/9307, source/model hashes, unchanged
root-cause scoring, recommendation proxies and separate software versus
experimental reporting gates before model inference. Both methods are
evaluated on the same 162 operational snapshots; hidden truth is joined
only after decisions. Every result, rejected annotation and provider
response is retained under `data/phase4/final_hybrid_qwen3_14b_v1/`.

The fresh deterministic and hybrid predictions matched case for case:
67/162 (41.36%) accuracy and 98/162 (60.49%) abstention. The hybrid's
truth-proxy verification-test exact-set rate improved over the old generic
report (98/162 versus 72/162), with four explicit model-output rejections.
The predeclared synthetic reporting gate passed. A post-final exploratory
deterministic policy comparator reached 99/162 on that proxy, showing that
the observed system gain cannot be credited to LLM reasoning. The comparator
was neither frozen nor independently validated; its read-only method and
limits are documented separately in
[PHASE4_EXPLORATORY_POLICY.md](PHASE4_EXPLORATORY_POLICY.md). The
full root-cause audit, grounding, latency, token use and limitations are in
[PHASE4_REMEDIATION.md](PHASE4_REMEDIATION.md). Phase 5 has not begun.

## Phase 5 validation boundary

The dashboard is evaluated as software integration using Python API/regression tests, a live seeded PostgreSQL/ClickHouse workflow, frontend type checking, lint, component tests, a production build, and Playwright end-to-end workflows. Six browser screenshots document the implemented views. These checks do not constitute a fresh statistical or LLM performance evaluation. Phase 3 and Phase 4 frozen metrics remain separate and unchanged. See `PHASE5_REPORT.md` for the commands and observed results.
