BEGIN;
-- One row: the outcome of the most recent automatic scan. It lets readers tell
-- an aborted, failed or partly skipped scan from one that found no anomalies.
CREATE TABLE IF NOT EXISTS anomaly_scan_status (
  id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  outcome text NOT NULL CHECK (outcome IN ('completed','completed_with_skips','aborted','failed')),
  detail text,
  candidate_cohorts integer,
  created integer NOT NULL DEFAULT 0,
  skipped integer,
  finished_at timestamptz NOT NULL
);
INSERT INTO schema_migrations(version,description)
VALUES (11,'last automatic anomaly scan outcome') ON CONFLICT DO NOTHING;
COMMIT;
