-- Add recipe context without modifying the frozen Phase 3 v1 view.
CREATE VIEW IF NOT EXISTS optitrace.canonical_analysis_v2 AS
SELECT measurement_id,
       any(instrument_id) AS instrument_id,
       any(factory_id) AS factory_id,
       any(device_time) AS device_time,
       any(collector_time) AS collector_time,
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
FROM optitrace.measurement_attempts
WHERE validation_version = 1 AND measurement_id IS NOT NULL
GROUP BY measurement_id
HAVING uniqExact(payload_hash) = 1
   AND uniqExact(normalized_hash) = 1
   AND uniqExact(validation_status) = 1
   AND any(validation_status) = 'valid';
