\set ON_ERROR_STOP on
-- Pharmaceutical evidence gate aligned with academic policy contract v3 (migration 009).
--  * Non-synthetic batches use medical_rag.academic_pair_unblocked() with the batch mapping
--    authorization and mapping restrictions, so descriptive legacy labels never hide authorized rows.
--  * Synthetic fixtures need no positive authorization but are still subject to denials, scope
--    conflicts, malformed authorization and restriction review; they no longer apply the legacy
--    use_status label check that made synthetic and non-synthetic decisions diverge.
-- Historical migrations 003, 004, 006 and 008 are unchanged.
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_test', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Pharma policy contract v3 migration requires a disposable V2 test or staging database';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 10
) AS apply_migration \gset
\if :apply_migration
CREATE OR REPLACE FUNCTION pharma.academic_evidence_allowed(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    mapping jsonb, synthetic boolean
) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    WITH input AS (
        SELECT COALESCE(NULLIF(mapping->'authorization', 'null'::jsonb), mapping->'academic_authorization') AS batch_auth
    )
    SELECT CASE
        WHEN synthetic THEN
            NOT medical_rag.has_academic_restriction(asset_metadata)
            AND NOT medical_rag.has_academic_restriction(version_metadata)
            AND NOT medical_rag.has_academic_restriction(mapping)
            AND medical_rag.academic_authorization_state(asset_metadata->'academic_authorization', false)
                NOT IN ('denied', 'out_of_scope', 'malformed')
            AND medical_rag.academic_authorization_state(version_metadata->'academic_authorization', false)
                NOT IN ('denied', 'out_of_scope', 'malformed')
            AND medical_rag.academic_authorization_state(batch_auth, true)
                NOT IN ('denied', 'out_of_scope', 'malformed')
            AND asset_metadata->'academic_review'->'status' IS DISTINCT FROM '"declined"'::jsonb
            AND version_metadata->'academic_review'->'status' IS DISTINCT FROM '"declined"'::jsonb
        ELSE
            medical_rag.academic_pair_unblocked(
                asset_metadata, version_metadata, asset_status, version_status, batch_auth, mapping
            )
    END
    FROM input
$$;

INSERT INTO medical_rag.schema_migrations (version, name) VALUES (10, 'pharma_policy_contract_v3');
\endif
COMMIT;
