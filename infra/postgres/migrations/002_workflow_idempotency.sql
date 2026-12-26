BEGIN;
CREATE TABLE IF NOT EXISTS workflow_requests (
    actor_key text NOT NULL,
    route_key text NOT NULL,
    idempotency_key text NOT NULL,
    body_hash text NOT NULL,
    response_json jsonb NOT NULL,
    expires_at timestamptz NOT NULL,
    PRIMARY KEY(actor_key, route_key, idempotency_key)
);
CREATE INDEX IF NOT EXISTS workflow_requests_expiry_idx ON workflow_requests(expires_at);
INSERT INTO schema_migrations(version, description)
VALUES (2, 'workflow idempotency') ON CONFLICT (version) DO NOTHING;
COMMIT;
