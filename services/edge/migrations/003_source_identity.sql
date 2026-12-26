CREATE INDEX IF NOT EXISTS outbox_source_identity_idx ON outbox(source_hash,instrument_id);
