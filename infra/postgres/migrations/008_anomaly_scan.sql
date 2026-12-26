BEGIN;
CREATE TABLE IF NOT EXISTS anomaly_scan_state (
  instrument_id uuid NOT NULL REFERENCES instruments(id),
  metric_code text NOT NULL REFERENCES metrics(code),
  last_measurement_id uuid,
  active boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(instrument_id,metric_code)
);
INSERT INTO schema_migrations(version,description)
VALUES (8,'idempotent operational anomaly scan state') ON CONFLICT DO NOTHING;
COMMIT;
