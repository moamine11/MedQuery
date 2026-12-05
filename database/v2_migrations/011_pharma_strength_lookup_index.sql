\set ON_ERROR_STOP on
-- Forward index migration for strength-only pharma lookups.
-- Historical migration 003_pharma.sql remains unchanged at its committed state.
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_test', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Pharma strength lookup index migration requires a disposable V2 test or staging database';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 11
) AS apply_migration \gset
\if :apply_migration
CREATE INDEX IF NOT EXISTS pharma_strength_lookup ON pharma.observations (strength_key)
    WHERE strength_key IS NOT NULL;

INSERT INTO medical_rag.schema_migrations (version, name) VALUES (11, 'pharma_strength_lookup_index');
\endif
COMMIT;
