BEGIN;
ALTER TABLE calibration_alerts ADD COLUMN IF NOT EXISTS resolved_at timestamptz;
ALTER TABLE calibration_alerts DROP CONSTRAINT IF EXISTS calibration_alerts_kind_check;
ALTER TABLE calibration_alerts ADD CONSTRAINT calibration_alerts_kind_check CHECK (
  kind IN ('upcoming_expiration','expired_certification','failed_calibration',
    'overdue_maintenance','missing_verification','pending_assignment'));
CREATE INDEX IF NOT EXISTS calibration_alerts_open_idx
  ON calibration_alerts(instrument_id,kind) WHERE resolved_at IS NULL;
INSERT INTO schema_migrations(version,description)
VALUES (7,'Phase 7B calibration alert episodes and failed calibration status')
ON CONFLICT(version) DO NOTHING;
COMMIT;
