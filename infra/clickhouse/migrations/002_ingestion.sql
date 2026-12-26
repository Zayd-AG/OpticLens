ALTER TABLE optitrace.measurement_attempts ADD COLUMN IF NOT EXISTS raw_payload_encoding LowCardinality(String) DEFAULT 'utf8';
ALTER TABLE optitrace.measurement_attempts ADD COLUMN IF NOT EXISTS late_arrival UInt8 DEFAULT 0;

CREATE VIEW IF NOT EXISTS optitrace.invalid_attempts_v1 AS
SELECT attempt_id,
       any(measurement_id) AS measurement_id,
       any(instrument_id) AS instrument_id,
       any(validation_reasons) AS validation_reasons,
       any(kafka_ingest_time) AS kafka_ingest_time,
       count() AS delivery_attempts
FROM optitrace.measurement_attempts
WHERE validation_version = 1 AND validation_status = 'invalid'
GROUP BY attempt_id;
