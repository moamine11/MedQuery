\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_test', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Pharma authorization contract migration requires a disposable V2 test or staging database';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 8
) AS apply_migration \gset
\if :apply_migration
CREATE OR REPLACE FUNCTION pharma.academic_evidence_allowed(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    mapping jsonb, synthetic boolean
) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT CASE
        WHEN synthetic THEN
            NOT medical_rag.has_academic_restriction(asset_metadata)
            AND NOT medical_rag.has_academic_restriction(version_metadata)
            AND NOT medical_rag.has_academic_restriction(mapping)
            AND medical_rag.academic_authorization_state(asset_metadata->'academic_authorization', false)
                NOT IN ('denied', 'out_of_scope', 'malformed')
            AND medical_rag.academic_authorization_state(version_metadata->'academic_authorization', false)
                NOT IN ('denied', 'out_of_scope', 'malformed')
            AND medical_rag.academic_authorization_state(
                COALESCE(NULLIF(mapping->'authorization', 'null'::jsonb), mapping->'academic_authorization'),
                true
            ) NOT IN ('denied', 'out_of_scope', 'malformed')
            AND asset_status NOT IN ('restricted', 'prohibited')
            AND version_status NOT IN ('restricted', 'prohibited')
        ELSE
            medical_rag.academic_pair_unblocked(
                asset_metadata, version_metadata, asset_status, version_status,
                COALESCE(NULLIF(mapping->'authorization', 'null'::jsonb), mapping->'academic_authorization'),
                mapping
            )
    END
$$;

INSERT INTO medical_rag.schema_migrations (version, name) VALUES (8, 'pharma_authorization_contract');
\endif
COMMIT;
