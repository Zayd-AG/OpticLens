BEGIN;
CREATE TABLE IF NOT EXISTS technician_availability (
    id uuid PRIMARY KEY,
    operator_id uuid NOT NULL REFERENCES operators(id),
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (ends_at > starts_at),
    EXCLUDE USING gist (operator_id WITH =,
        tstzrange(starts_at,ends_at,'[)') WITH &&)
);
CREATE INDEX IF NOT EXISTS technician_availability_time_idx
    ON technician_availability(operator_id,starts_at);
CREATE TABLE IF NOT EXISTS investigation_agent_runs (
    id uuid PRIMARY KEY,
    investigation_id uuid NOT NULL REFERENCES investigations(id),
    method text NOT NULL CHECK (method IN
        ('deterministic_rule','fixed_summary_llm','tool_calling_llm')),
    report_json jsonb NOT NULL,
    model text,
    provider text,
    tool_call_count integer NOT NULL CHECK (tool_call_count >= 0),
    input_tokens integer NOT NULL CHECK (input_tokens >= 0),
    output_tokens integer NOT NULL CHECK (output_tokens >= 0),
    latency_ms double precision NOT NULL CHECK (latency_ms >= 0),
    estimated_api_cost_usd numeric(20,9),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS investigation_agent_runs_inv_idx
    ON investigation_agent_runs(investigation_id,created_at DESC);
ALTER TABLE maintenance_tasks
    ADD COLUMN IF NOT EXISTS scheduled_start_at timestamptz,
    ADD COLUMN IF NOT EXISTS scheduled_end_at timestamptz;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='task_schedule_complete') THEN
        ALTER TABLE maintenance_tasks ADD CONSTRAINT task_schedule_complete CHECK (
            (scheduled_start_at IS NULL AND scheduled_end_at IS NULL) OR
            (scheduled_start_at IS NOT NULL AND scheduled_end_at > scheduled_start_at));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='task_technician_no_overlap') THEN
        ALTER TABLE maintenance_tasks ADD CONSTRAINT task_technician_no_overlap
            EXCLUDE USING gist (assignee_id WITH =,
                tstzrange(scheduled_start_at,scheduled_end_at,'[)') WITH &&)
            WHERE (assignee_id IS NOT NULL AND scheduled_start_at IS NOT NULL
                   AND status <> 'cancelled');
    END IF;
END $$;
INSERT INTO schema_migrations(version,description)
VALUES (3,'calibration technician availability and task scheduling')
ON CONFLICT (version) DO NOTHING;
COMMIT;
