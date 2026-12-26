# OptiTrace contracts

## Phase 5B compatibility contract (under owner review)

`raw_measurement.v1.schema.json` is unchanged and remains valid. `raw_measurement.v2.schema.json` retains the same durable measurement identity and adds exact source station provenance and nullable operator, lot and environmental readings. A V2 event with source provenance must include its source vendor, original record and hash together. Firmware extension fields are bounded. The edge registry requires a factory-specific, source-specific exact alias before an incoming station identifier can resolve to a canonical instrument; it preserves the source identifier for audit. An unknown, ambiguous or conflicting alias requires an explicit human registry decision and cannot be silently normalized.

Version selection is explicit at stream normalization. Unsupported versions, missing required identity/unit fields, renamed required fields, unexpected null/type changes, incompatible units and invalid reference context quarantine with distinct reasons. The raw payload is retained. Optional V2 metadata remains null when absent. Existing canonical columns remain stable; the additive `canonical_analysis_v2` ClickHouse view supplies recipe context for capability analysis without changing Phase 3 `canonical_analysis_v1` reads. PostgreSQL migration 006 permits one-sided product specification limits and adds instrument reference tolerances and the calibration scheduler/alert ledger. These are additive operational contracts; Phase 3/4 frozen evaluation artifacts are unchanged.

This file is the implementation contract, not a record of deployed schemas. All times are UTC RFC 3339 on the wire and `timestamptz`/`DateTime64(6, 'UTC')` in storage. IDs are UUID strings except human-readable factory, metric, product, lot, recipe, and unit codes. Decimal readings travel as strings to avoid JSON floating-point ambiguity. Reject unknown required enum values; additive optional fields require a minor schema revision. A breaking change requires a new topic or API major version and a migration plan.

Phase 2 implementation details, vendor schema fields, and current recovery semantics are in [INGESTION.md](INGESTION.md). The four JSON Schema files in `contracts/` are the executable wire contracts. The illustrative DDL below is a design sketch; SQL migrations define the actual storage columns, ordering, and indexes. The current stream treats future clock skew as `invalid` with `future_device_time`, while `time_untrusted` remains reserved for a reviewed time-quality workflow.

## Kafka

| Topic | Key | Value | Retention and purpose |
| --- | --- | --- | --- |
| `measurements.raw.v1` | `instrument_id` UTF-8 | `RawMeasurementV1` JSON UTF-8, max 16 KiB | Configured 7 days in local Compose; durable transport and replay window |
| `measurements.normalized.v1` | `instrument_id` UTF-8 | `NormalizedMeasurementV1` JSON | Derived at least once after warehouse write; consumers use `event_id` and hashes |
| `measurements.invalid.v1` | parseable `instrument_id`, otherwise `attempt_id` | `InvalidMeasurementV1` JSON | Invalid Kafka inputs; durable evidence also lives in ClickHouse |
| `measurements.alert.v1` | intended `instrument_id` | `AlertV1` JSON | Contract and topic reserved; no Phase 2 producer |

Start with 24 partitions and replication factor 1 in single-node local Compose. Replication factor 1 is **not** host fault tolerance. Do not report Kafka acknowledgement as permanent archival. Production-style deployment would need replication and tested off-host backup. Producer uses `acks=all`, idempotent producer, bounded retries, and no reordering per key. Those settings reduce duplicates but do not replace consumer idempotence. Kafka header `contract_version=1`; payload has the same version and is authoritative. Key/payload instrument mismatch is invalid. The maximum message size is enforced at the collector and checked again at Spark.

### `RawMeasurementV1`

```json
{
  "schema_version": 1,
  "measurement_id": "UUIDv5",
  "instrument_id": "UUID",
  "factory_id": "F01",
  "boot_id": "UUID",
  "sample_seq": 42,
  "cycle_id": "UUID",
  "device_time": "2026-01-01T00:00:00.000000Z",
  "collector_time": "2026-01-01T00:00:01.000000Z",
  "product_id": "P0001",
  "lot_id": "L0001",
  "recipe_id": "R01",
  "operator_id": "UUID",
  "ambient_temp_c": "22.000",
  "metric_code": "optical_transmission",
  "value_decimal": "94.1234",
  "unit": "percent",
  "device_status": "ok",
  "reference_id": null,
  "supersedes_measurement_id": null
}
```

`measurement_id` uses UUIDv5 with fixed namespace `9e4c5071-c8f3-4aa3-bec8-7dc83e4b2a69` and name `<lowercase instrument UUID>:<lowercase boot UUID>:<base-10 sample_seq>`. Sequence starts at zero or greater and never repeats within a boot. `cycle_id` groups scalar readings from one physical cycle; each scalar still requires its own sequence. The collector serializes the event once, persists those exact UTF-8 bytes in SQLite, and publishes the same bytes on every retry. On a device retransmission, it compares source fields with the committed row and returns that row's acknowledgement without changing `collector_time` or bytes; a changed source field under the same identity is a local conflict. `payload_hash = SHA-256(raw bytes)` is calculated by Spark and stored in ClickHouse. The original v1 analytical view treated distinct raw bytes as a conflict; **the operational Phase 7B.2 material-identity view does not**, because a recollection after outbox loss can change collector time alone. It compares the versioned validated material tuple and retains raw hashes and timestamps for lineage. Collector and Kafka metadata are not added by rewriting the raw value.

`operator_id` and `ambient_temp_c` are optional v1 context fields added in Phase 1; temperature is a decimal string in degrees Celsius. The Phase 1 simulator uses only `optical_transmission` (`percent`), `alignment_error` (`mrad`), and `resolution` (`lp/mm`). `device_status` is `ok`, `warning`, or `error`. `reference_id` is required for a reference artefact reading and null for a production reading. A reference reading must use a reference recipe/metric declared in PostgreSQL; it must not carry a production `product_id`. In v1 `supersedes_measurement_id` must be null; corrections are reserved for a later, audited contract. Factory and instrument mapping is checked against a versioned registry snapshot for analysis, not by mutating source values. Registry mismatch is a data-quality flag and excludes attribution until resolved.

Validation checks schema version, required fields, UUID and timestamp syntax, identity recomputation, finite decimal within declared metric bounds, known metric/unit conversion, status, source size, and clock skew. An out-of-range or status-error sample remains in the attempt ledger with a reason and is excluded from statistical reads. A merely late sample is valid. Phase 2 retains future-clock-skewed samples as `invalid` with `future_device_time`; a later reviewed `time_untrusted` path requires its own acceptance gate. Units normalize to the metric's canonical unit through an explicit versioned conversion table; unknown units are invalid. The vendor adapter rounds conversions half-even to 9 decimal places before Spark validation, with the original source record retained.

### Edge SQLite outbox

```sql
CREATE TABLE outbox (
  measurement_id TEXT PRIMARY KEY,
  instrument_id TEXT NOT NULL,
  source_hash TEXT NOT NULL,
  raw_payload BLOB NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('pending','acked')),
  created_at REAL NOT NULL,
  broker_acked_at REAL,
  kafka_partition INTEGER,
  kafka_offset INTEGER,
  attempts INTEGER NOT NULL DEFAULT 0,
  next_attempt_at REAL NOT NULL,
  last_error TEXT
);
CREATE INDEX outbox_due_idx ON outbox(state, next_attempt_at, created_at);
```

Use WAL, `synchronous=FULL` for the durability claim, transactions for insert and acknowledgement, and a single writer per edge database. Reuse of an ID with a different hash is rejected and logged locally; reuse with the same hash is an idempotent accept. Device acknowledgement follows successful SQLite commit. Kafka acknowledgement follows broker response. Purging acknowledged rows requires a retention policy and a durable raw export/backfill design; v1 may retain them for the bounded demo. `pending` rows are retried after restart. SQLite integrity checks and backup/restore procedures are part of the edge acceptance gate.

## ClickHouse measurement attempt ledger

Illustrative DDL (migrations own exact syntax and codecs):

```sql
CREATE TABLE measurement_attempts (
  attempt_id String,
  measurement_id Nullable(UUID),
  payload_hash FixedString(64),
  normalized_hash Nullable(FixedString(64)),
  raw_payload String,
  kafka_topic LowCardinality(String),
  kafka_partition UInt16,
  kafka_offset UInt64,
  schema_version UInt16,
  validation_version UInt16,
  validation_status LowCardinality(String),
  validation_reasons Array(String),
  instrument_id Nullable(UUID),
  factory_id LowCardinality(Nullable(String)),
  boot_id Nullable(UUID),
  sample_seq Nullable(UInt64),
  cycle_id Nullable(UUID),
  device_time Nullable(DateTime64(6, 'UTC')),
  collector_time Nullable(DateTime64(6, 'UTC')),
  product_id Nullable(String),
  lot_id Nullable(String),
  recipe_id Nullable(String),
  metric_code LowCardinality(Nullable(String)),
  value_normalized Nullable(Decimal64(9)),
  canonical_unit LowCardinality(Nullable(String)),
  reference_id Nullable(String),
  ingested_at DateTime64(6, 'UTC')
) ENGINE = MergeTree
PARTITION BY toYYYYMM(coalesce(device_time, ingested_at))
ORDER BY (coalesce(factory_id, ''), coalesce(metric_code, ''),
          coalesce(instrument_id, toUUID('00000000-0000-0000-0000-000000000000')),
          coalesce(device_time, ingested_at),
          coalesce(measurement_id, toUUID('00000000-0000-0000-0000-000000000000')),
          kafka_partition, kafka_offset);
```

Malformed JSON may lack a parseable ID; `attempt_id` is a deterministic string derived from topic/partition/offset and `measurement_id` is nullable. The same `attempt_id` can be inserted repeatedly after a replay. Validation status is `valid`, `invalid`, or `time_untrusted`; reasons use stable codes. Exact source bytes are size-capped and access restricted. `ingested_at` is operational metadata and must not participate in logical conflict detection.

The original v1 canonical relation is parameterized by one explicit `validation_version` and groups by `measurement_id` over rows with a parseable ID. A valid attempt has `normalized_hash`, a SHA-256 hash of the original normalized serialization. That historical relation admits a measurement only when `uniqExact(payload_hash)=1`, `uniqExact(normalized_hash)=1`, `uniqExact(validation_status)=1`, and status is `valid`. **Operational reads now use the additive material-identity v2 relation** from `005_material_identity.sql`: it groups validation-v1 attempts globally by ID and admits one exact validated material tuple with one valid decision. Different raw hashes caused solely by collector/delivery metadata do not create a material conflict. Genuine material differences or decision differences do. Both historical and new views remain available; raw attempts and hashes are immutable. Conflict detection must consider all attempts for an ID **before** filtering a returned cohort by factory, metric, or time. A malformed event without an ID is counted by `attempt_id`. Revalidation at a new validation version needs a separate material-key/view design and must not silently mix decisions. Queries use canonical measurements, not raw attempt counts, for analytical denominators and charts. Exact grouping at 10 million remains unmeasured; optimization requires proof that global conflict detection survives filtering.

`Decimal64(9)` is an example, not universally sufficient: metric scale and maximum magnitude must be checked in migration tests, and a wider decimal chosen if needed. This explicit check prevents overflow or silent precision loss. Cross-month duplicate IDs can land in different partitions if device time differs; canonical grouping must span all relevant partitions or identify conflicts by ID independent of partition. A device-time correction is prohibited in v1, reducing that case but not removing malicious or corrupt input.

Phase 1's executable migration is `infra/clickhouse/migrations/001_measurements.sql`. It uses `Decimal(20,9)` for normalized values and ingestion-month partitioning so malformed or skewed device times remain storable. Its global views implement canonical grouping and conflict detection at `validation_version=1`; future validation versions require corresponding versioned views or parameterized queries. The illustrative DDL above is not an exact copy of that migration.

## PostgreSQL workflow and metadata

Use UUID primary keys, UTC `timestamptz`, foreign keys, `NOT NULL` and check constraints, and migration-managed enums or constrained text. Essential logical tables:

| Table | Key fields | Indexes / invariant |
| --- | --- | --- |
| `factories` | `id`, `code`, `name` | Unique `code` |
| `instruments` | `id`, `factory_id`, `serial`, `type`, `status`, `installed_at`, `version` | Unique `(factory_id, serial)`; `(factory_id, status)`; optimistic `version` |
| `metrics` | `code`, `canonical_unit`, `decimal_scale`, `min_value`, `max_value`, `direction` | Unique code; bounds and scale validated |
| `instrument_metric_capability` | `instrument_id`, `metric_code`, `recipe_id`, `effective_from`, `effective_to` | Composite time-range lookup; non-overlap per capability |
| `reference_artefacts` | `id`, `metric_code`, `nominal_value`, `uncertainty`, `valid_from`, `valid_to` | `(metric_code, valid_from)`; active interval check |
| `product_specifications` | `id`, `recipe_id`, `metric_code`, `lower_limit`, `upper_limit`, `effective_from`, `effective_to`, `revision` | `(recipe_id, metric_code, effective_from)`; non-overlapping effective intervals |
| `calibration_events` | `id`, `instrument_id`, `reference_id`, `performed_at`, `result`, `as_found`, `as_left`, `uncertainty`, `operator`, `certificate_ref` | `(instrument_id, performed_at DESC)`; immutable evidence after signoff |
| `anomaly_reports` | `id`, `report_version`, `instrument_id`, `metric_code`, `window_start`, `window_end`, `classification`, `score`, `data_through`, `algorithm_version`, `config_hash`, `evidence_json`, `created_at` | `(instrument_id, window_end DESC)`; unique deterministic run key |
| `investigations` | `id`, `anomaly_report_id`, `status`, `assignee`, `summary`, `version`, `created_at`, `updated_at` | `(status, updated_at)`; optimistic `version` |
| `investigation_hypotheses` | `id`, `investigation_id`, `rank`, `cause_code`, `supporting_evidence`, `contradicting_evidence`, `model_provenance` | Unique `(investigation_id, rank)`; evidence IDs required |
| `maintenance_tasks` | `id`, `instrument_id`, `investigation_id`, `action_code`, `status`, `due_at`, `assignee`, `version` | `(status, due_at)`, `(instrument_id, status)`; human approval before execution |
| `audit_records` | `id`, `actor_id`, `action`, `entity_type`, `entity_id`, `before_json`, `after_json`, `at`, `request_id` | `(entity_type, entity_id, at)`; append only |

Calibration events are evidence with uncertainty and certificate provenance; a maintenance task is a workflow proposal, not a calibration record. PostgreSQL transactions atomically update a workflow row and append its audit record. API retries use an `Idempotency-Key` for create operations, persisted with request hash and response; reused keys with changed bodies return conflict. No database-level foreign key spans PostgreSQL and ClickHouse: `measurement_id` references in evidence are checked through the analytical tool and include query time/watermark.

## REST API `/api/v1`

All endpoints use JSON, stable machine-readable error codes, request IDs, ISO timestamps, and cursor pagination. Maximum window and page sizes are configured; defaults: 24-hour trend window, max 31 days, page size 100, max 500. A query has `data_through` plus `generated_at`; a stale source is shown explicitly. The API never silently treats missing evidence as zero anomaly.

Read endpoints require the `viewer` role; investigation writes require `investigator`; task execution/completion requires `maintainer`. A local admin credential may supply all roles during single-user development. Authentication and factory scope are enforced server-side. List responses use `{ "items": [], "next_cursor": null, "data_through": "...", "generated_at": "..." }`. Cursors encode a stable sort key and query/filter hash; mismatched filters or expired cursors return 400, and fresh writes may appear in a later traversal. Single-object responses include `data_through` when they depend on measurements. `POST .../runs` and `POST .../draft` return `{ "job_id": "UUID", "status": "queued" }`; a `GET /jobs/{id}` endpoint returns queued/running/succeeded/failed, result ID, and a safe failure code. Jobs and create operations persist idempotency keys for a configured 24-hour minimum, bound to actor and body hash. The response must document the exact retention in OpenAPI.

| Method/path | Request | Response / behavior |
| --- | --- | --- |
| `GET /health/live` | none | Process liveness only |
| `GET /health/ready` | none | Dependency status and lag summary; 503 if core reads unavailable |
| `GET /factories` | cursor, limit | Factory IDs and names |
| `GET /instruments` | factory, status, cursor, limit | Registry list and last known data freshness |
| `GET /instruments/{id}` | none | Metadata, capabilities, latest calibration and task summary |
| `GET /measurements` | instrument, metric, start/end, optional recipe/lot, cursor | Canonical valid points with IDs, value/unit/time, quality flags, `data_through` |
| `GET /data-quality` | factory/time/issue filters | Invalid, conflict, skew and lag counts; never raw bytes to ordinary viewers |
| `GET /jobs/{id}` | none | Job status, result ID or safe failure code; caller/factory scoped |
| `GET /anomalies` | factory/instrument/metric/window/status, cursor | Versioned report summaries |
| `GET /anomalies/{id}` | none | Algorithm/config versions, sample sizes, intervals, evidence IDs, classification and limitations |
| `POST /anomalies/runs` | cohort, closed time window, baseline ID, algorithm config ID; idempotency key | 202 with run ID; bounded asynchronous deterministic computation |
| `GET /investigations/{id}` | none | State, linked report, hypotheses, evidence and audit summary |
| `POST /investigations` | anomaly report ID; idempotency key | 201 draft investigation, or prior response on retry |
| `POST /investigations/{id}/draft` | model adapter/config; idempotency key | 202 draft job; deterministic report remains authoritative |
| `PATCH /investigations/{id}` | status/assignee/summary plus expected version | 200 new version and audit; 409 on concurrent edit |
| `POST /maintenance-tasks` | investigation ID, instrument ID, action code, due date; idempotency key | 201 proposed task plus audit |
| `PATCH /maintenance-tasks/{id}` | allowed status transition plus expected version | 200 new version and audit; execution/completion requires maintain role |

`GET /dashboard/overview` includes `anomaly_screening` with `outcome` (`completed`, `completed_with_skips`, `aborted`, `failed` or `not_recorded`), `detail` and `finished_at`. Only `completed` means that every candidate cohort was screened.

Report `classification` is one of `instrument_suspected`, `product_suspected`, `process_suspected`, `inconclusive`, or `no_signal`; the last means adequate data with no detected signal, not a defect class. `score` is a calibrated/statistical statistic with named definition, never an unsupported probability of cause. API errors use `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`. Use 400 for malformed query, 401/403 for auth, 404 for missing ID, 409 for version/idempotency conflict, 422 for valid JSON violating domain rules, 429 for quota, 503 for unavailable dependency. A dependency failure must not return an empty success list.

## Recovery and consistency contract

| Failure point | Required result |
| --- | --- |
| Device retransmits after SQLite commit | Same ID/hash accepted once locally; conflicting hash flagged |
| Edge restarts before Kafka acknowledgement | Pending row republishes; warehouse canonical count remains one |
| Kafka acknowledgement arrives, edge crashes before SQLite mark | Duplicate publish possible; canonical count remains one |
| Spark crashes before/after ClickHouse insert but before checkpoint | Microbatch replays; attempts may multiply; canonical count remains one |
| Invalid payload arrives | Attempt/reason is retained; valid aggregates do not include it |
| Late valid payload arrives | It enters historical window; affected report becomes stale and must be rerun/versioned |
| PostgreSQL write conflicts | No partial workflow/audit commit; caller receives 409 and can reread |
| ClickHouse or PostgreSQL is unavailable | Bounded retry/503; never substitute stale data without marking its watermark |
| Kafka retention expires before replay | Recovery requires archived raw data; without it the gap is reported as irrecoverable |

An end-to-end acknowledgement is not claimed. Operators can compare edge accepted counts, Kafka offsets, ledger distinct attempts, canonical samples, invalid events, and conflicts by instrument/time bucket to reconcile gaps.

## Additive v1 certified-reference event revision

The executable raw v1 schema now permits `product_id=null` and `lot_id=null`
**only** when `reference_id` is a UUID and `recipe_id=REF`. Production events
still require nonempty string product/lot and null reference ID. All previous
production event bytes, IDs, schema_version=1, topic names, and normalization
semantics remain valid. `certified_reference_json_v1` is an explicit new
source vendor, not a reinterpretation of Aster or Prism records. The
normalized v1 event may include `reference_id`; absence means production.
Malformed reference context is quarantined with its original bytes. A
syntactically valid but expired certificate is retained as a valid event;
certificate eligibility is checked against PostgreSQL's existing
`reference_artefacts` metadata at analysis time. The simulator's certificate
metadata uses the same id, nominal, uncertainty, valid_from, valid_to,
certificate_ref and metric concepts. There is no new database migration:
PostgreSQL `001_core.sql` and ClickHouse `001_measurements.sql` already provide
the required fields. Never join a reference to a certificate using the
certificate name or inferred metric alone; use its UUID and validity window.

## Phase 3 acceptance and Phase 4 incremental compatibility

The later warehouse cohort acceptance review added ClickHouse
`003_analysis_context.sql`, preserving the previous canonical view and raw
event interface. This resolved the warehouse cohort read limitation for
direct-ledger loading; Kafka/Spark scale and automatic certificate metadata
import remain future work. See [PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md).

Phase 4 currently implements the workflow routes and a synchronous
`GET /investigations/{id}/deterministic-draft` extension. The contracted
asynchronous `POST /investigations/{id}/draft` job is not implemented. The
workflow create routes require an `Idempotency-Key` header and retain keys for
24 hours. PostgreSQL `002_workflow_idempotency.sql` is additive. Existing
report, investigation, maintenance and audit tables remain unchanged. See
[PHASE4_PROGRESS.md](PHASE4_PROGRESS.md) for the implemented route list.

## Phase 4 agent and calibration additions

The later owner-provided Phase 4 scope adds `POST
/investigations/{id}/agent-report` for a bounded window and method
(`deterministic_rule`, `fixed_summary_llm`, `tool_calling_llm`). It returns a
validated structured report plus persisted run ID. When no provider is
configured, only the deterministic method is available; the API does not
substitute a model silently. Model draft runs can propose action codes but
cannot approve or execute maintenance. The earlier asynchronous model job
contract remains unimplemented and is not represented as complete.

`GET /instruments/{id}/certification` returns signed calibration/certificate
status and an expiration alert. `GET /anomalies/{id}/maintenance-recommendation`
returns a proposal with `requires_human_approval=true`.
`POST /technician-availability` creates a human-maintained availability
window, and `PATCH /maintenance-tasks/{id}/schedule` requires maintainer
authorization, expected version, approved task, active technician, full
availability, due-date compliance and no overlapping appointment. PostgreSQL
`003_calibration_schedule.sql` adds availability, scheduled task columns and
agent run provenance. Previous migrations and event formats remain valid.
See [PHASE4_REPORT.md](PHASE4_REPORT.md).

Phase 4 remediation adds the `hybrid` agent-report method. Its persisted
`report_json` includes the deterministic root cause, annotation status,
evidence-grounded explanation notes, and any explicit fallback reason. The
model cannot change the root-cause code. PostgreSQL migration
`004_hybrid_agent_method.sql` expands the allowed method values to `hybrid`
and `hybrid_explicit_deterministic_fallback`; it retains all existing rows and
is rerunnable. No measurement event contract changes.

## Phase 5 dashboard contracts

FastAPI routes under `/dashboard` provide factory and instrument summaries; bounded measurement, reference, batch, calibration, investigation, maintenance, technician and audit reads; Phase 3 chart, gauge, agreement and environmental outputs; and ingestion health. Pagination is bounded to 500 rows (usually 100); time windows require aware timestamps and are at most ten years for historical reads. Analytical results include scope, units and sample sizes where defined. Specification limits are never inferred from control limits. Unmeasured stream metrics use an explicit `unavailable` status.

The job contract is `POST /investigations/{id}/jobs` with `Idempotency-Key`, `{start,baseline_end,end,method}` and a maximum 31-day range. A job progresses through `queued`, `running`, `succeeded`, `failed` or `cancelled`; attempts and error codes are retained. `GET /investigation-jobs/{id}` returns current status. Migration `005_dashboard_jobs.sql` adds the queue and attempt tables and a unique job link to agent runs. Existing measurement and maintenance contracts remain compatible. Phase 4 approval endpoints remain the only authority for maintenance state transitions.
