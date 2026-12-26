BEGIN;
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version integer PRIMARY KEY,
    description text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS factories (
    id uuid PRIMARY KEY,
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    timezone text NOT NULL DEFAULT 'UTC',
    CHECK (code <> '' AND name <> '')
);

CREATE TABLE IF NOT EXISTS instruments (
    id uuid PRIMARY KEY,
    factory_id uuid NOT NULL REFERENCES factories(id),
    serial text NOT NULL,
    instrument_type text NOT NULL,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','maintenance','retired')),
    installed_at timestamptz NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    UNIQUE (factory_id, serial)
);
CREATE INDEX IF NOT EXISTS instruments_factory_status_idx ON instruments(factory_id, status);

CREATE TABLE IF NOT EXISTS operators (
    id uuid PRIMARY KEY,
    factory_id uuid NOT NULL REFERENCES factories(id),
    operator_code text NOT NULL,
    active boolean NOT NULL DEFAULT true,
    UNIQUE (factory_id, operator_code)
);

CREATE TABLE IF NOT EXISTS manufacturing_batches (
    id uuid PRIMARY KEY,
    factory_id uuid NOT NULL REFERENCES factories(id),
    batch_code text NOT NULL UNIQUE,
    recipe_id text NOT NULL,
    started_at timestamptz NOT NULL,
    ended_at timestamptz,
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX IF NOT EXISTS batches_factory_started_idx ON manufacturing_batches(factory_id, started_at DESC);

CREATE TABLE IF NOT EXISTS products (
    id uuid PRIMARY KEY,
    batch_id uuid NOT NULL REFERENCES manufacturing_batches(id),
    product_code text NOT NULL UNIQUE,
    part_number integer NOT NULL CHECK (part_number > 0),
    UNIQUE (batch_id, part_number)
);

CREATE TABLE IF NOT EXISTS metrics (
    code text PRIMARY KEY,
    canonical_unit text NOT NULL,
    decimal_scale smallint NOT NULL CHECK (decimal_scale BETWEEN 0 AND 9),
    min_value numeric(20,9) NOT NULL,
    max_value numeric(20,9) NOT NULL,
    direction text NOT NULL CHECK (direction IN ('higher','lower','target')),
    CHECK (max_value > min_value)
);

CREATE TABLE IF NOT EXISTS instrument_metric_capability (
    instrument_id uuid NOT NULL REFERENCES instruments(id),
    metric_code text NOT NULL REFERENCES metrics(code),
    recipe_id text NOT NULL,
    effective_from timestamptz NOT NULL,
    effective_to timestamptz,
    PRIMARY KEY (instrument_id, metric_code, recipe_id, effective_from),
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX IF NOT EXISTS capability_lookup_idx ON instrument_metric_capability(instrument_id, metric_code, recipe_id, effective_from DESC);
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'capability_no_overlap') THEN
        ALTER TABLE instrument_metric_capability ADD CONSTRAINT capability_no_overlap
            EXCLUDE USING gist (instrument_id WITH =, metric_code WITH =, recipe_id WITH =,
                tstzrange(effective_from, effective_to, '[)') WITH &&);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS reference_artefacts (
    id uuid PRIMARY KEY,
    metric_code text NOT NULL REFERENCES metrics(code),
    nominal_value numeric(20,9) NOT NULL,
    uncertainty numeric(20,9) NOT NULL CHECK (uncertainty >= 0),
    valid_from timestamptz NOT NULL,
    valid_to timestamptz NOT NULL,
    certificate_ref text NOT NULL,
    CHECK (valid_to > valid_from)
);
CREATE INDEX IF NOT EXISTS artefacts_metric_valid_idx ON reference_artefacts(metric_code, valid_from DESC);

CREATE TABLE IF NOT EXISTS product_specifications (
    id uuid PRIMARY KEY,
    recipe_id text NOT NULL,
    metric_code text NOT NULL REFERENCES metrics(code),
    lower_limit numeric(20,9) NOT NULL,
    upper_limit numeric(20,9) NOT NULL,
    effective_from timestamptz NOT NULL,
    effective_to timestamptz,
    revision text NOT NULL,
    UNIQUE (recipe_id, metric_code, revision),
    CHECK (upper_limit > lower_limit),
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX IF NOT EXISTS specs_effective_idx ON product_specifications(recipe_id, metric_code, effective_from DESC);
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'specs_no_overlap') THEN
        ALTER TABLE product_specifications ADD CONSTRAINT specs_no_overlap
            EXCLUDE USING gist (recipe_id WITH =, metric_code WITH =,
                tstzrange(effective_from, effective_to, '[)') WITH &&);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS calibration_events (
    id uuid PRIMARY KEY,
    instrument_id uuid NOT NULL REFERENCES instruments(id),
    reference_id uuid NOT NULL REFERENCES reference_artefacts(id),
    performed_at timestamptz NOT NULL,
    result text NOT NULL CHECK (result IN ('pass','fail','adjusted')),
    as_found numeric(20,9) NOT NULL,
    as_left numeric(20,9) NOT NULL,
    uncertainty numeric(20,9) NOT NULL CHECK (uncertainty >= 0),
    operator_id uuid NOT NULL REFERENCES operators(id),
    certificate_ref text NOT NULL,
    signed_off_at timestamptz
);
CREATE INDEX IF NOT EXISTS calibration_instrument_time_idx ON calibration_events(instrument_id, performed_at DESC);
CREATE OR REPLACE FUNCTION reject_signed_calibration_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.signed_off_at IS NOT NULL THEN
        RAISE EXCEPTION 'signed calibration events are immutable';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS calibration_no_signed_mutation ON calibration_events;
CREATE TRIGGER calibration_no_signed_mutation BEFORE UPDATE OR DELETE ON calibration_events
    FOR EACH ROW EXECUTE FUNCTION reject_signed_calibration_mutation();

CREATE TABLE IF NOT EXISTS anomaly_reports (
    id uuid PRIMARY KEY,
    report_version integer NOT NULL CHECK (report_version > 0),
    instrument_id uuid REFERENCES instruments(id),
    metric_code text NOT NULL REFERENCES metrics(code),
    window_start timestamptz NOT NULL,
    window_end timestamptz NOT NULL,
    classification text NOT NULL CHECK (classification IN ('instrument_suspected','product_suspected','process_suspected','inconclusive','no_signal')),
    score numeric(20,9),
    data_through timestamptz NOT NULL,
    algorithm_version text NOT NULL,
    config_hash text NOT NULL,
    evidence_json jsonb NOT NULL,
    run_key text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_key, report_version),
    CHECK (window_end > window_start)
);
CREATE INDEX IF NOT EXISTS anomaly_instrument_window_idx ON anomaly_reports(instrument_id, window_end DESC);

CREATE TABLE IF NOT EXISTS investigations (
    id uuid PRIMARY KEY,
    anomaly_report_id uuid NOT NULL REFERENCES anomaly_reports(id),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','open','resolved','closed')),
    assignee_id uuid REFERENCES operators(id),
    summary text NOT NULL DEFAULT '',
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS investigations_status_updated_idx ON investigations(status, updated_at DESC);

CREATE TABLE IF NOT EXISTS investigation_hypotheses (
    id uuid PRIMARY KEY,
    investigation_id uuid NOT NULL REFERENCES investigations(id),
    rank integer NOT NULL CHECK (rank > 0),
    cause_code text NOT NULL,
    supporting_evidence jsonb NOT NULL DEFAULT '[]'::jsonb,
    contradicting_evidence jsonb NOT NULL DEFAULT '[]'::jsonb,
    model_provenance jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (investigation_id, rank)
);

CREATE TABLE IF NOT EXISTS maintenance_tasks (
    id uuid PRIMARY KEY,
    instrument_id uuid NOT NULL REFERENCES instruments(id),
    investigation_id uuid NOT NULL REFERENCES investigations(id),
    action_code text NOT NULL,
    status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','approved','in_progress','completed','cancelled')),
    due_at timestamptz,
    assignee_id uuid REFERENCES operators(id),
    approved_by uuid REFERENCES operators(id),
    approved_at timestamptz,
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    CHECK (status IN ('proposed','cancelled') OR (approved_by IS NOT NULL AND approved_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS tasks_status_due_idx ON maintenance_tasks(status, due_at);
CREATE INDEX IF NOT EXISTS tasks_instrument_status_idx ON maintenance_tasks(instrument_id, status);

CREATE TABLE IF NOT EXISTS audit_records (
    id uuid PRIMARY KEY,
    actor_id uuid,
    action text NOT NULL,
    entity_type text NOT NULL,
    entity_id uuid NOT NULL,
    before_json jsonb,
    after_json jsonb,
    at timestamptz NOT NULL DEFAULT now(),
    request_id uuid NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_entity_time_idx ON audit_records(entity_type, entity_id, at DESC);

CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_records is append only';
END;
$$;
DROP TRIGGER IF EXISTS audit_no_update_delete ON audit_records;
CREATE TRIGGER audit_no_update_delete BEFORE UPDATE OR DELETE ON audit_records
    FOR EACH ROW EXECUTE FUNCTION reject_audit_mutation();

INSERT INTO schema_migrations(version, description) VALUES (1, 'core metadata and workflow')
ON CONFLICT (version) DO NOTHING;
COMMIT;

