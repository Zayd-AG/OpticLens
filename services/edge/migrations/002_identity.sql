CREATE TABLE IF NOT EXISTS station_instruments (
  instrument_id TEXT PRIMARY KEY,
  factory_code TEXT NOT NULL,
  registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS station_aliases (
  factory_code TEXT NOT NULL,
  source_vendor TEXT NOT NULL,
  source_identifier TEXT NOT NULL,
  instrument_id TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('active','conflicted','rejected')),
  registered_at TEXT NOT NULL,
  PRIMARY KEY(factory_code,source_vendor,source_identifier,instrument_id)
);
CREATE TABLE IF NOT EXISTS station_alias_decisions (
  id TEXT PRIMARY KEY,
  factory_code TEXT NOT NULL,
  source_vendor TEXT NOT NULL,
  source_identifier TEXT NOT NULL,
  instrument_id TEXT,
  action TEXT NOT NULL,
  actor TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS station_alias_lookup ON station_aliases(factory_code,source_vendor,source_identifier);
