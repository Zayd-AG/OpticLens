BEGIN;
INSERT INTO schema_migrations(version,description)
VALUES (4,'hybrid agent method migration 004 previously applied without ledger entry')
ON CONFLICT(version) DO NOTHING;
INSERT INTO schema_migrations(version,description)
VALUES (10,'complete ordered migration ledger')
ON CONFLICT(version) DO NOTHING;
COMMIT;
