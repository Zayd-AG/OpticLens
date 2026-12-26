CREATE DATABASE IF NOT EXISTS optitrace;

CREATE TABLE IF NOT EXISTS optitrace.measurement_attempts (
    attempt_id String,
    measurement_id Nullable(UUID),
    payload_hash FixedString(64),
    normalized_hash Nullable(FixedString(64)),
    raw_payload String,
    kafka_topic LowCardinality(String),
    kafka_partition UInt16,
    kafka_offset UInt64,
    kafka_ingest_time Nullable(DateTime64(6, 'UTC')),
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
    operator_id Nullable(UUID),
    ambient_temp_c Nullable(Decimal(8,3)),
    metric_code LowCardinality(Nullable(String)),
    value_normalized Nullable(Decimal(20,9)),
    canonical_unit LowCardinality(Nullable(String)),
    reference_id Nullable(String),
    ingested_at DateTime64(6, 'UTC') DEFAULT now64(6),
    CONSTRAINT valid_status CHECK validation_status IN ('valid','invalid','time_untrusted'),
    CONSTRAINT valid_normalized_hash CHECK validation_status != 'valid' OR isNotNull(normalized_hash)
) ENGINE = MergeTree
PARTITION BY toYYYYMM(ingested_at)
ORDER BY (validation_version, coalesce(factory_id, ''), coalesce(metric_code, ''),
          coalesce(instrument_id, toUUID('00000000-0000-0000-0000-000000000000')),
          coalesce(device_time, ingested_at),
          coalesce(measurement_id, toUUID('00000000-0000-0000-0000-000000000000')),
          attempt_id);

CREATE VIEW IF NOT EXISTS optitrace.canonical_measurements_v1 AS
SELECT measurement_id,
       any(instrument_id) AS instrument_id,
       any(factory_id) AS factory_id,
       any(device_time) AS device_time,
       any(collector_time) AS collector_time,
       any(product_id) AS product_id,
       any(lot_id) AS lot_id,
       any(recipe_id) AS recipe_id,
       any(operator_id) AS operator_id,
       any(metric_code) AS metric_code,
       any(value_normalized) AS value_normalized,
       any(canonical_unit) AS canonical_unit,
       any(reference_id) AS reference_id,
       count() AS delivery_attempts
FROM optitrace.measurement_attempts
WHERE validation_version = 1 AND measurement_id IS NOT NULL
GROUP BY measurement_id
HAVING uniqExact(payload_hash) = 1
   AND uniqExact(normalized_hash) = 1
   AND uniqExact(validation_status) = 1
   AND any(validation_status) = 'valid';

CREATE VIEW IF NOT EXISTS optitrace.measurement_conflicts_v1 AS
SELECT measurement_id,
       uniqExact(payload_hash) AS distinct_payloads,
       uniqExact(normalized_hash) AS distinct_normalizations,
       uniqExact(validation_status) AS distinct_decisions,
       count() AS delivery_attempts
FROM optitrace.measurement_attempts
WHERE validation_version = 1 AND measurement_id IS NOT NULL
GROUP BY measurement_id
HAVING distinct_payloads > 1 OR distinct_normalizations > 1 OR distinct_decisions > 1;

