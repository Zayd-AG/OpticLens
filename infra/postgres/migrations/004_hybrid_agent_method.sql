BEGIN;

-- Additive method vocabulary for the existing provenance table. No prior
-- rows or event contracts change. Replaying this migration is safe.
ALTER TABLE investigation_agent_runs
    DROP CONSTRAINT IF EXISTS investigation_agent_runs_method_check;
ALTER TABLE investigation_agent_runs
    ADD CONSTRAINT investigation_agent_runs_method_check CHECK (method IN
        ('deterministic_rule', 'fixed_summary_llm', 'tool_calling_llm',
         'hybrid', 'hybrid_explicit_deterministic_fallback'));

COMMIT;
