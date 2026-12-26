-- Additive analytical view. Conflict checks remain global by measurement_id
-- before factory/time filtering, matching canonical_measurements_v1.
CREATE VIEW IF NOT EXISTS optitrace.canonical_analysis_v1 AS
SELECT measurement_id,
       any(instrument_id) AS instrument_id,
       any(factory_id) AS factory_id,
       any(device_time) AS device_time,
       any(product_id) AS product_id,
       any(lot_id) AS lot_id,
       any(metric_code) AS metric_code,
       any(value_normalized) AS value_normalized,
       any(canonical_unit) AS canonical_unit,
       any(reference_id) AS reference_id,
       any(operator_id) AS operator_id,
       any(ambient_temp_c) AS ambient_temp_c,
       count() AS delivery_attempts
FROM optitrace.measurement_attempts
WHERE validation_version = 1 AND measurement_id IS NOT NULL
GROUP BY measurement_id
HAVING uniqExact(payload_hash) = 1
   AND uniqExact(normalized_hash) = 1
   AND uniqExact(validation_status) = 1
   AND any(validation_status) = 'valid';

