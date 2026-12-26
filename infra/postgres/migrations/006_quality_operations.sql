BEGIN;
-- A specification may be one-sided. Existing two-sided rows remain valid.
DO $$ DECLARE name text; BEGIN
  SELECT c.conname INTO name FROM pg_constraint c
  WHERE c.conrelid='product_specifications'::regclass AND c.contype='c'
    AND pg_get_constraintdef(c.oid) LIKE '%upper_limit > lower_limit%' LIMIT 1;
  IF name IS NOT NULL AND name <> 'spec_bounds_valid' THEN
    EXECUTE format('ALTER TABLE product_specifications DROP CONSTRAINT %I',name);
  END IF;
END $$;
ALTER TABLE product_specifications ALTER COLUMN lower_limit DROP NOT NULL;
ALTER TABLE product_specifications ALTER COLUMN upper_limit DROP NOT NULL;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='spec_bounds_valid') THEN
    ALTER TABLE product_specifications ADD CONSTRAINT spec_bounds_valid CHECK (
      (lower_limit IS NOT NULL OR upper_limit IS NOT NULL) AND
      (lower_limit IS NULL OR upper_limit IS NULL OR upper_limit>lower_limit));
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS instrument_reference_tolerances (
  instrument_id uuid NOT NULL REFERENCES instruments(id),
  metric_code text NOT NULL REFERENCES metrics(code),
  tolerance numeric(20,9) NOT NULL CHECK(tolerance>0),
  effective_from timestamptz NOT NULL,
  configured_by text NOT NULL,
  PRIMARY KEY(instrument_id,metric_code)
);

CREATE TABLE IF NOT EXISTS calibration_scheduler_runs (
  local_date date PRIMARY KEY,
  status text NOT NULL CHECK(status IN ('running','succeeded','failed')),
  worker_id uuid NOT NULL,
  lease_until timestamptz,
  started_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  attempt_count integer NOT NULL DEFAULT 1 CHECK(attempt_count>0),
  error_code text
);
CREATE TABLE IF NOT EXISTS calibration_alerts (
  id uuid PRIMARY KEY,
  fingerprint text NOT NULL UNIQUE,
  instrument_id uuid NOT NULL REFERENCES instruments(id),
  task_id uuid REFERENCES maintenance_tasks(id),
  kind text NOT NULL CHECK(kind IN ('upcoming_expiration','expired_certification',
    'overdue_maintenance','missing_verification','pending_assignment')),
  observed_at timestamptz NOT NULL,
  local_date date NOT NULL,
  details jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS calibration_alerts_instrument_idx ON calibration_alerts(instrument_id,created_at DESC);
INSERT INTO schema_migrations(version,description) VALUES (6,'Phase 5B one-sided specifications, reference tolerances and recurring calibration alerts')
ON CONFLICT(version) DO NOTHING;
COMMIT;
