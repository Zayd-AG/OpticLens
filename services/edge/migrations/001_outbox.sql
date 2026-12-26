CREATE TABLE IF NOT EXISTS outbox (
    measurement_id TEXT PRIMARY KEY,
    instrument_id TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    raw_payload BLOB NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','acked')),
    created_at REAL NOT NULL,
    broker_acked_at REAL,
    kafka_partition INTEGER,
    kafka_offset INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS outbox_due_idx ON outbox(state,next_attempt_at,created_at);
CREATE TABLE IF NOT EXISTS local_quarantine (
    quarantine_id TEXT PRIMARY KEY,
    vendor TEXT NOT NULL,
    source_payload BLOB NOT NULL,
    reason TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_line INTEGER NOT NULL,
    first_seen_at REAL NOT NULL
);
