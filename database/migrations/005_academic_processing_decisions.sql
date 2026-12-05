\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag', 'medical_rag_test', 'medical_rag_v2_pharma_staging', 'medical_rag_v2') THEN
        RAISE EXCEPTION 'Academic processing migration requires an explicitly selected MedQuery schema';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 5
) AS apply_migration \gset
\if :apply_migration
ALTER TABLE medical_rag.document_versions
    ADD COLUMN academic_metadata jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(academic_metadata) = 'object');
ALTER TABLE medical_rag.document_assets
    ADD COLUMN academic_metadata jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(academic_metadata) = 'object');

CREATE FUNCTION medical_rag.standing_academic_authorization(auth jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT COALESCE(auth @> '{
        "authorization_status": "USER_AUTHORIZED",
        "usage_scope": "INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH",
        "academic_processing_allowed": true
    }'::jsonb AND auth->>'authorization_basis'
        IN ('PROJECT_OWNER_DECLARATION', 'SUPERVISOR_AUTHORIZATION'), false)
$$;

CREATE FUNCTION medical_rag.has_academic_restriction(metadata jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT CASE
        WHEN metadata IS NULL THEN false
        WHEN metadata ? 'processing_restrictions'
            THEN metadata->'processing_restrictions' <> '[]'::jsonb
        ELSE false
    END
$$;

CREATE FUNCTION medical_rag.academic_pair_unblocked(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    batch_authorization jsonb DEFAULT NULL, batch_metadata jsonb DEFAULT NULL
) RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT NOT medical_rag.has_academic_restriction(asset_metadata)
       AND NOT medical_rag.has_academic_restriction(version_metadata)
       AND NOT medical_rag.has_academic_restriction(batch_metadata)
       AND (
           medical_rag.standing_academic_authorization(batch_authorization)
           OR medical_rag.standing_academic_authorization(
               COALESCE(asset_metadata->'academic_authorization', version_metadata->'academic_authorization')
           )
           OR (
               NOT (asset_metadata ? 'academic_authorization' OR version_metadata ? 'academic_authorization')
               AND asset_status NOT IN ('restricted', 'prohibited')
               AND version_status NOT IN ('restricted', 'prohibited')
           )
       )
$$;

INSERT INTO medical_rag.schema_migrations (version, name) VALUES (5, 'academic_processing_decisions');
\endif
COMMIT;
