# Phase 1 decisions and alternatives

These choices apply to the local engineering environment and simulator. They do not establish production suitability.

| Decision | Reason | Alternative considered / consequence |
| --- | --- | --- |
| One Kafka 4.1.2 KRaft broker/controller | Small local stack without ZooKeeper; version pinned | Multi-broker Kafka would offer replicated durability but exceed this phase's local resource budget. Single broker loses data if its volume is lost. |
| PostgreSQL 17.6 for workflow metadata; ClickHouse 25.8.11.66 for attempt ledger | Reflect different transaction and analytical read patterns in the architecture | One PostgreSQL database would be simpler. Reassess after measured 1 million runs; cross-database transactions remain unavailable. |
| Explicit rerunnable SQL migrations, no migration framework yet | Only one migration per database and no runtime Python DB dependencies | Alembic/Flyway adds lifecycle machinery; add when schema evolution needs checksum tracking and rollback process. Existing schema drift is not fully detected by `IF NOT EXISTS`. |
| Append-only ClickHouse `MergeTree` attempts plus global canonical/conflict views | Exact logical duplicate counting and conflict exclusion despite replay | `ReplacingMergeTree` alone can hide conflicting bytes and relies on merge state for reads. Global grouping is expensive and must be profiled. |
| Partition ClickHouse attempts by ingestion month and order by version/factory/metric/instrument/event time/ID | Invalid and clock-skewed attempts still have an ingestion timestamp; sort supports common filters | Partitioning by device time can misplace malformed events and cross-partition conflicts. The canonical view groups globally before cohort filters, so date pruning is limited. |
| Standard-library streaming NDJSON generator | Runs without paid services or Python packages; exact seed/file hashes | NumPy vectorization could be faster but adds dependency and makes file-streaming behavior harder to inspect. Benchmark before changing. |
| Ground truth in a separate directory with sparse per-event labels | Future operational services need only events and metadata; truth can be excluded from mounts | Same-file truth fields are convenient but leak answers to analytics/agents. Directory separation is a deployment boundary, not filesystem access control by itself. |
| Fixed synthetic optical metric ranges with configuration failure on overflow | Makes invalid fault magnitudes visible and avoids silent clipping | Truncating samples would bias distributions and obscure the additive model. Real physical ranges require domain validation. |
| Balanced Gauge R&R block plus matched production pairs | Provides a known crossing and independent peer comparisons for later statistical methods | Random production assignment alone would not guarantee enough crossed observations. The study is synthetic and does not itself validate a real measurement system. |

Phase 1 extends the proposed raw event v1 with optional `operator_id` and `ambient_temp_c` context fields. It emits only three optical metrics; the metric/unit table and JSON Schema are versioned contracts. No existing running consumer exists to migrate. A later consumer must validate the version and preserve these fields without treating synthetic truth as operational data.

The local Compose deployment uses host-bound plaintext ports and environment-supplied passwords. It needs resource sizing, backup/restore, stronger access control, and multi-node durability before any production claim. PostgreSQL, ClickHouse, and Kafka were exercised through the local Docker acceptance suite on 2026-12-24; see `docs/PHASE1_REPORT.md` for measured results and remaining limits.

