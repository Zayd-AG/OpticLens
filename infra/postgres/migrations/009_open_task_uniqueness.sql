BEGIN;
CREATE UNIQUE INDEX IF NOT EXISTS maintenance_one_open_action_idx
  ON maintenance_tasks(investigation_id,action_code)
  WHERE status IN ('proposed','approved','in_progress');
INSERT INTO schema_migrations(version,description)
VALUES (9,'prevent duplicate open maintenance actions') ON CONFLICT DO NOTHING;
COMMIT;
