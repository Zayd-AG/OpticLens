# Phase 2 ingestion design and operation

## Phase 5B extensions (under owner review)

The Phase 2 V1 path and at-least-once attempt ledger remain in place. Phase 5B edge migration 002 adds an exact alias registry scoped to factory and source vendor. `scripts/manage_station_identity.py` is the human registration/resolution entry point; the source station ID is retained, and uncertain mappings quarantine instead of using string similarity. Raw V2 permits missing operator, batch and environmental readings while retaining nulls. Missing instrument identity, measurement unit and valid reference context are breaking. Explicit schema-version dispatch records unsupported versions and incompatible field/type/unit changes as quarantined attempts, retaining the original payload. The existing canonical analytical view remains available; the additive recipe-aware view supports process capability. Ingestion health exposes canonical metadata completeness and ingest-time schema incidents. No unmeasured Kafka lag or collector backlog is presented as measured.

OptiTrace is a local synthetic engineering project. Phase 2 implements a SQLite edge outbox, Kafka transport, a PySpark Structured Streaming validation job, and an append-only ClickHouse attempt ledger. It does not implement analytics, alerts, an agent, or a frontend.

## Vendor input contracts

Both adapters require a durable device session and a sequence that never repeats within that session. `measurement_id` is UUIDv5 of canonical instrument UUID, boot UUID, and decimal sequence. Replaying the same source fields keeps the original persisted event bytes and ID; changing fields under the same ID creates a local quarantine record. Each metric must use its own sequence even when readings share a `cycle_id`.

| Schema | Input | Identity | Required fields | Units |
| --- | --- | --- | --- | --- |
| `aster_csv_v1` | UTF-8 CSV, one header and one row per measurement | `instrument_id`, `session_id`, `sample_seq`; boot UUID is UUIDv5 of instrument and session | `factory_id,instrument_id,session_id,sample_seq,cycle_id,device_time,product_id,lot_id,recipe_id,operator_id,metric_code,reading,unit,ambient_temp_c` | Transmission `percent` or `fraction`; alignment `mrad` or `degree`; resolution `lp/mm` or `cycles/mm` |
| `prism_json_v1` | UTF-8 JSON Lines, one object per line | `instrument`, `boot`, `sequence` | `factory,instrument,boot,sequence,cycle,timestamp,part,batch,recipe,operator,measurement,temperature_c`; `measurement` has `kind,value,unit` | `kind`: `transmission`, `alignment`, `resolving_power`; same physical units as Aster |

Input readings are decimal **strings**. Device timestamps are explicit UTC RFC 3339 values. The conversion table is in `services/edge/vendors.py`: fraction × 100 to percent, degree × 17.453292519943295 to mrad, and cycles/mm = lp/mm. Values are rounded half-even to 9 decimal places at the vendor adapter, then checked against metric ranges by Spark. This is a documented conversion decision, not a metrology-certified conversion. Unknown fields/schema/unit are quarantined locally. The full source record and its SHA-256 hash accompany the canonical raw event so Spark can independently recompute the adapter result. Aster and Prism examples are in `tests/fixtures/`.

## Topics and partitioning

| Topic | Partitions | Key | Value / status |
| --- | ---: | --- | --- |
| `measurements.raw.v1` | 24 | `instrument_id` | `RawMeasurementV1`; published by edge |
| `measurements.normalized.v1` | 24 | `instrument_id` | `NormalizedMeasurementV1`; published by Spark after ClickHouse write |
| `measurements.invalid.v1` | 12 | `instrument_id` if parseable, else `attempt_id` | `InvalidMeasurementV1`; published by Spark after ClickHouse write |
| `measurements.alert.v1` | 6 | intended `instrument_id` | `AlertV1` contract reserved for Phase 3; no producer |

Kafka preserves append order only within one partition. A consistent instrument key routes its messages together while partition count and key mapping stay fixed. Independent publishers, offline replay, and Spark retries can produce duplicate or out-of-device-time-order records. Repartitioning can move a key, so historical per-key order across a partition-count change is not guaranteed. No global factory order is claimed. Local Kafka has replication factor 1 and seven-day retention.

## Durability, recovery, and idempotency

The collector commits a raw event to SQLite WAL with `synchronous=FULL` before Kafka publication. The outbox has `pending` and `acked` states, retry count and next attempt time, broker partition/offset, and error text. A single collector writer per database is required. A bounded batch sends byte-identical stored events with Kafka `acks=all` and producer idempotence. A successful delivery callback commits the ack transition in SQLite. Failures and delivery timeouts retain `pending` and use exponential backoff with deterministic jitter capped at 30 seconds. Restarting the collector reads the same pending row. An outage beyond Kafka retention, disk loss before SQLite commit, or failure of the host is outside this local guarantee. The current implementation retains acked rows and does not enforce an outbox capacity quota or export/archive. Operators must monitor and size the disk; there is no automatic purge.

Spark uses a durable named checkpoint volume. It reads the raw topic with `failOnDataLoss=true`, validates the JSON Schema and vendor provenance, and records every consumed Kafka offset as a ClickHouse attempt. `attempt_id = topic:partition:offset` is stable across Spark replay. `measurement_id` remains stable across edge replay. Invalid source records stay in SQLite `local_quarantine`; malformed or invalid raw Kafka messages are stored as invalid ClickHouse attempts and emitted to `measurements.invalid.v1`. Raw bytes in ClickHouse are base64 encoded; `raw_payload_encoding` records that fact. Event, collector, and Kafka broker times are distinct. A device event more than 24 hours older than broker time is flagged `late_arrival=1` but remains valid. Future device time more than five minutes ahead is invalid in Phase 2 and retained with a reason. This is a policy refinement of the proposed `time_untrusted` state; the untrusted-clock review workflow is not implemented.

The ClickHouse sink is written **before** derived Kafka topics. A sink error fails the Spark microbatch and prevents checkpoint progress. A crash after the sink write replays the offsets and can insert duplicate physical rows. A crash after one derived-topic write can republish derived events on retry. Derived event IDs are deterministic and consumers must deduplicate and detect conflicting payloads; derived topics are not the canonical analytical source. Phase 3 analytics must query `canonical_measurements_v1`, which globally groups **all** attempts for a measurement ID and includes it exactly once only if payload, normalized result, and validation status agree. `measurement_conflicts_v1` shows disagreement. `invalid_attempts_v1` groups invalid rows by stable Kafka attempt ID. MergeTree primary/order keys do not enforce uniqueness. No asynchronous merge is needed for correctness. A downstream consumer that reads physical rows or sums normalized-topic records directly can double-count and violates the contract.

The first migration created `measurement_attempts` partitioned by ingestion month and ordered by validation version, factory, metric, instrument, event time, ID and attempt ID. Ingestion-month partitioning keeps delayed attempts in the current storage partition. Canonical and conflict views must aggregate across all partitions, including merges; event time alone is insufficient. Versioned validation is currently `1`. Adding a new validation rule requires a new version and a reviewed view/contract transition.

## Local commands (PowerShell)

```powershell
$env:PATH = "$(Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin');$env:PATH"
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
uv sync --extra test --extra ingest
docker compose up -d --wait
./scripts/migrate.ps1
./scripts/migrate_ingestion.ps1
docker compose --profile stream build spark
uv run --extra ingest python -m services.edge --db data/edge.db ingest --vendor aster_csv_v1 --file tests/fixtures/aster.csv
uv run --extra ingest python -m services.edge --db data/edge.db status
uv run --extra ingest python -m services.edge --db data/edge.db publish --bootstrap localhost:19092
docker compose --profile stream run --rm --no-deps -e STREAM_ONCE=1 spark
```

Repeat `publish` or run it on a scheduler during outages. The one-shot Spark command processes available offsets then exits. For a continuing local stream, use `docker compose --profile stream up -d spark` after building. Do not change the checkpoint path while expecting a resumed stream; a new path reprocesses from the configured starting offset. The first Spark run needs to fetch the pinned Kafka connector to the persistent Ivy volume and thus needs network access or prepopulated local cache.

Real infrastructure fault test (uses the running local stack, creates a unique test topic, temporarily stops ClickHouse, and writes `data/phase2/integration_result.json`):

```powershell
$env:OPTITRACE_DOCKER = Join-Path (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin') 'docker.exe'
$env:OPTITRACE_PHASE2_INTEGRATION = '1'
uv run --extra test --extra ingest pytest -q tests/test_phase2_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_PHASE2_INTEGRATION
```

The Phase 1 isolated Compose integration test uses the same host ports, so stop the main stack before running that test and restart it afterward.

## Decisions and alternatives

- **Append-only attempts plus exact views:** chosen over `ReplacingMergeTree` because a background merge cannot guarantee an immediately deduplicated read. Cost: exact global aggregation may be expensive at 10 million events; benchmark and consider a materialized canonical table only with proven conflict-safe update semantics.
- **SQLite outbox:** chosen for offline edge persistence without another local service. It assumes one writer and one durable disk; a fleet coordinator or synchronous broker dependency would complicate offline behavior.
- **Spark microbatch with a small driver-side batch:** `maxOffsetsPerTrigger=1000` bounds driver materialization and ClickHouse HTTP insertion size. This is simple for the initial fixture, not yet a 1-million-throughput claim; partitioned `foreachPartition` writes would require explicit atomicity/replay tests before adoption.
- **ClickHouse before derived Kafka:** avoids an invalid event disappearing from the warehouse when Kafka succeeds but ClickHouse fails. There is no transaction spanning the two sinks; derived-topic consumers handle at-least-once replay.
- **No silent repair:** range, key, schema, provenance and timestamp failures keep their original evidence and stable reasons. Late events stay valid and flagged.

## Certified reference ingestion (Phase 3 remediation)

The edge `certified_reference_json_v1` adapter accepts JSON Lines with exact
fields `factory_id`, `instrument_id`, `boot_id`, `sample_seq`, `cycle_id`,
`device_time`, `reference_id`, `operator_id`, `metric_code`, `reading`, `unit`
and `ambient_temp_c`. It computes the existing stable UUIDv5 measurement ID,
persists bytes in SQLite before Kafka publication, and rejects a changed
source record under the same identity. Spark's existing raw topic reader
checks null product/lot and `recipe_id=REF`, retains the reference ID in
ClickHouse and the derived normalized event, and quarantines invalid context.
Certification expiry is assessed during statistical analysis; ingestion
preserves the observed reading even when the certificate later proves stale.
The live integration fixture verifies valid reference ingestion and invalid
context quarantine without changing topic names or partition keys.
