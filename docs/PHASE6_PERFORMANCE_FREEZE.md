# Phase 6 performance and reliability evaluation freeze

This is the owner-authorized remaining Phase 6 benchmark scope. The completed supplemental Phase 5B benchmarks and their artifacts remain separate and are not rerun. No Phase 7 work or speculative worker fix is authorized. The accepted Phase 5 source archive and Phase 3/4/5B evaluations remain read-only.

## Scale workloads

- Reuse the accepted one-million-event synthetic development file `data/operational/large_acceptance/measurements.ndjson` (manifest seed 20260101, SHA-256 `0db1a155b4834057c2c96852b3889ffcfabc4034b967f452a47fb0b026221fca`). Use its first 100,000 events for 100K and all 1,000,000 for 1M. No restricted truth file enters the ingestion process.
- Convert each canonical simulator row back to the documented Aster source fields in the benchmark harness, with a unique durable session per workload. Exercise existing `EdgeStore.ingest`, SQLite outbox, `publish_due` with 5,000-row batches, a unique 24-partition Kafka raw topic, the unchanged Spark local[2] availableNow job with `MAX_OFFSETS_PER_TRIGGER=1000`, ClickHouse attempts and exact canonical view. Keep default schemas and numerical algorithms. Record conversion/edge, publish, Spark, and full pipeline timings separately.
- Record source count/hash, edge outbox accepted/acked, Kafka end offsets, ClickHouse attempt and canonical counts, invalid/conflict counts, and sample ID reconciliation. Measure collector-to-warehouse lag using recorded collector and warehouse ingest times, with the caveat that the workload is published in stages and device timestamps are historical.
- Sample host CPU/memory and Docker container CPU/memory/storage where available, plus before/after disk free space. Record raw samples, not only peaks. Warm/cold process status and competing services are disclosed.
- Attempt the optional 10M stretch only if the 1M run reconciles, remains under 30 minutes, and at least 40 GiB disk free remains. Do not extrapolate a result or hide an omitted stretch run.

## Comparisons and failures

- Compare ClickHouse and PostgreSQL on the same benchmark measurement columns and cohort. Use a dedicated temporary PostgreSQL table loaded from the same source, and report load, count/group/filtered-query time and storage semantics separately from the production operational schema. State that PostgreSQL is not the production measurement warehouse and indexing/layout are benchmark choices.
- Measure concurrent API reads at declared concurrency 1, 4 and 16 on fixed seeded endpoints, with p50/p95/p99, errors and freshness. Do not send approval or maintenance mutations as a load test.
- Measure local Ollama/Qwen3 14B inference on fixed development prompts or incidents outside the frozen final model evaluation. Record exact model digest, warm/cold status, latency, token throughput, GPU memory and failure counts. Do not call paid providers or claim new root-cause accuracy.
- Reproduce the worker exit under a controlled database stop with stdout/stderr redirected to a benchmark log. Compare durable job/attempt/run rows before and after, distinguishing queued preservation, in-progress interruption, loss and duplication. The prior unlogged incident remains separate. Do not implement a worker fix.
- Record independent fault tolerance timings for Kafka/ClickHouse interruption and recovery using new benchmark topics or the existing opt-in fault test, preserving all unfavorable results and restoring the stack after each test.

## Reporting

Keep raw progress and per-stage summaries in new `data/phase6/` artifacts. Write the consolidated `docs/PHASE6_REPORT.md` with exact commands, hardware/runtime configuration, observed denominators, failures, limitations and the supplemental Phase 5B results. Full Phase 6 acceptance remains for owner review; none of these measurements validate real manufacturing use.
