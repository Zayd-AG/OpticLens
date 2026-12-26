BEGIN;
CREATE TABLE IF NOT EXISTS investigation_jobs (
    id uuid PRIMARY KEY,
    investigation_id uuid NOT NULL REFERENCES investigations(id),
    method text NOT NULL CHECK (method IN ('deterministic_rule','hybrid')),
    start_at timestamptz NOT NULL,
    baseline_end_at timestamptz NOT NULL,
    end_at timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts integer NOT NULL DEFAULT 2 CHECK (max_attempts BETWEEN 1 AND 5),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_owner uuid,
    lease_until timestamptz,
    result_run_id uuid UNIQUE REFERENCES investigation_agent_runs(id),
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (start_at < baseline_end_at AND baseline_end_at < end_at),
    CHECK (end_at - start_at <= interval '31 days')
);
CREATE INDEX IF NOT EXISTS investigation_jobs_pick_idx ON investigation_jobs(status,available_at,lease_until);
CREATE INDEX IF NOT EXISTS investigation_jobs_inv_idx ON investigation_jobs(investigation_id,created_at DESC);
CREATE TABLE IF NOT EXISTS investigation_job_attempts (
    job_id uuid NOT NULL REFERENCES investigation_jobs(id),
    attempt integer NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    outcome text,
    error_code text,
    PRIMARY KEY(job_id,attempt)
);
ALTER TABLE investigation_agent_runs ADD COLUMN IF NOT EXISTS job_id uuid UNIQUE REFERENCES investigation_jobs(id);
INSERT INTO schema_migrations(version,description) VALUES (5,'durable dashboard investigation jobs')
ON CONFLICT (version) DO NOTHING;
COMMIT;
