-- Additive validation-v1 material identity. Historical v1/v2 analytical views
-- and raw payloads are intentionally left unchanged.
CREATE VIEW IF NOT EXISTS optitrace.material_attempts_v2 AS
SELECT *, tuple(
    measurement_id, instrument_id, factory_id, boot_id, sample_seq,
    cycle_id, device_time, product_id, lot_id, recipe_id, operator_id,
    ambient_temp_c, metric_code, value_normalized, canonical_unit, reference_id,
    JSONExtractString(tryBase64Decode(raw_payload), 'device_status'),
    JSONExtractString(tryBase64Decode(raw_payload), 'source_vendor'),
    JSONExtractString(tryBase64Decode(raw_payload), 'source_hash'),
    JSONExtractString(tryBase64Decode(raw_payload), 'source_station_id'),
    JSONExtractRaw(tryBase64Decode(raw_payload), 'extensions'),
    JSONExtractString(tryBase64Decode(raw_payload), 'supersedes_measurement_id')
) AS material_key_v2
FROM optitrace.measurement_attempts
WHERE validation_version = 1 AND measurement_id IS NOT NULL;

-- Group globally by physical ID before any factory, metric or time filter.
CREATE VIEW IF NOT EXISTS optitrace.canonical_analysis_v3 AS
SELECT measurement_id,
       any(instrument_id) AS instrument_id,
       any(factory_id) AS factory_id,
       any(device_time) AS device_time,
       min(collector_time) AS collector_time,
       any(product_id) AS product_id,
       any(lot_id) AS lot_id,
       any(recipe_id) AS recipe_id,
       any(metric_code) AS metric_code,
       any(value_normalized) AS value_normalized,
       any(canonical_unit) AS canonical_unit,
       any(reference_id) AS reference_id,
       any(operator_id) AS operator_id,
       any(ambient_temp_c) AS ambient_temp_c,
       max(ingested_at) AS last_ingested_at,
       count() AS delivery_attempts
FROM optitrace.material_attempts_v2
GROUP BY measurement_id
HAVING uniqExact(material_key_v2) = 1
   AND uniqExact(validation_status) = 1
   AND any(validation_status) = 'valid';

CREATE VIEW IF NOT EXISTS optitrace.canonical_measurements_v2 AS
SELECT measurement_id, instrument_id, factory_id, device_time, collector_time,
       product_id, lot_id, recipe_id, operator_id, metric_code,
       value_normalized, canonical_unit, reference_id, delivery_attempts
FROM optitrace.canonical_analysis_v3;

CREATE VIEW IF NOT EXISTS optitrace.measurement_conflicts_v2 AS
SELECT measurement_id,
       uniqExact(payload_hash) AS distinct_payloads,
       uniqExact(normalized_hash) AS distinct_normalizations,
       uniqExact(material_key_v2) AS distinct_material_contents,
       uniqExact(validation_status) AS distinct_decisions,
       count() AS delivery_attempts
FROM optitrace.material_attempts_v2
GROUP BY measurement_id
HAVING distinct_material_contents > 1 OR distinct_decisions > 1;
