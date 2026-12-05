\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag', 'medical_rag_test', 'medical_rag_v2_pharma_staging', 'medical_rag_v2') THEN
        RAISE EXCEPTION 'Academic authorization contract migration requires an explicitly selected MedQuery schema';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 7
) AS apply_migration \gset
\if :apply_migration
CREATE OR REPLACE FUNCTION medical_rag.academic_authorization_state(
    auth jsonb,
    allow_reference boolean DEFAULT false
) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE
        WHEN auth IS NULL OR jsonb_typeof(auth) = 'null' THEN 'absent'
        WHEN jsonb_typeof(auth) <> 'object' THEN 'malformed'
        WHEN auth->'academic_processing_allowed' = 'false'::jsonb
          OR auth->>'authorization_status' IN (
              'DENIED', 'USER_DENIED', 'REVOKED', 'PROHIBITED', 'RESTRICTED', 'NOT_AUTHORIZED', 'UNAUTHORIZED'
          ) THEN 'denied'
        WHEN auth->>'authorization_status' = 'USER_AUTHORIZED'
         AND auth->>'authorization_basis' IN ('PROJECT_OWNER_DECLARATION', 'SUPERVISOR_AUTHORIZATION')
         AND auth->>'usage_scope' = 'INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH'
         AND auth->'academic_processing_allowed' = 'true'::jsonb THEN 'authorized'
        WHEN allow_reference
         AND NOT (
             auth ? 'authorization_status'
             OR auth ? 'authorization_basis'
             OR auth ? 'usage_scope'
             OR auth ? 'academic_processing_allowed'
         )
         AND COALESCE(auth->>'authority_reference' ~ '[^[:space:]]', false)
         AND COALESCE(auth->>'scope_reference' ~ '[^[:space:]]', false)
         AND COALESCE(auth->>'approved_on' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$', false)
         AND pg_input_is_valid(auth->>'approved_on', 'date') THEN 'authorized_reference'
        WHEN (auth ? 'usage_scope' AND COALESCE(auth->>'usage_scope', '') <> 'INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH')
          OR auth->>'authorization_status' = 'OUT_OF_SCOPE' THEN 'out_of_scope'
        ELSE 'malformed'
    END
$$;

CREATE OR REPLACE FUNCTION medical_rag.standing_academic_authorization(auth jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT medical_rag.academic_authorization_state(auth, false) = 'authorized'
$$;

CREATE OR REPLACE FUNCTION medical_rag.has_academic_restriction(metadata jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE
        WHEN metadata IS NULL OR jsonb_typeof(metadata) <> 'object' THEN false
        WHEN NOT (metadata ? 'processing_restrictions') THEN false
        WHEN jsonb_typeof(metadata->'processing_restrictions') = 'null' THEN false
        WHEN jsonb_typeof(metadata->'processing_restrictions') <> 'array' THEN true
        ELSE jsonb_array_length(metadata->'processing_restrictions') > 0
    END
$$;

CREATE OR REPLACE FUNCTION medical_rag.academic_pair_unblocked(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    batch_authorization jsonb DEFAULT NULL, batch_metadata jsonb DEFAULT NULL
) RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    WITH states AS (
        SELECT
            medical_rag.academic_authorization_state(asset_metadata->'academic_authorization', false) AS asset_auth,
            medical_rag.academic_authorization_state(version_metadata->'academic_authorization', false) AS version_auth,
            medical_rag.academic_authorization_state(batch_authorization, true) AS batch_auth
    )
    SELECT NOT medical_rag.has_academic_restriction(asset_metadata)
       AND NOT medical_rag.has_academic_restriction(version_metadata)
       AND NOT medical_rag.has_academic_restriction(batch_metadata)
       AND (
           SELECT
               asset_auth NOT IN ('denied', 'out_of_scope', 'malformed')
               AND version_auth NOT IN ('denied', 'out_of_scope', 'malformed')
               AND batch_auth NOT IN ('denied', 'out_of_scope', 'malformed')
               AND COALESCE(asset_metadata->'academic_review'->>'status', '') <> 'declined'
               AND COALESCE(version_metadata->'academic_review'->>'status', '') <> 'declined'
               AND (
                   asset_auth = 'authorized'
                   OR (asset_auth = 'absent' AND version_auth = 'authorized')
                   OR (
                       asset_auth = 'absent' AND version_auth = 'absent'
                       AND batch_auth IN ('authorized', 'authorized_reference')
                       AND asset_status NOT IN ('restricted', 'prohibited')
                       AND version_status NOT IN ('restricted', 'prohibited')
                   )
                   OR (
                       asset_auth = 'absent' AND version_auth = 'absent' AND batch_auth = 'absent'
                       AND asset_status = 'allowed' AND version_status = 'allowed'
                   )
                   OR (
                       asset_auth = 'absent' AND version_auth = 'absent' AND batch_auth = 'absent'
                       AND (
                           (
                               version_metadata->'academic_review'->>'status' = 'approved_for_academic_work'
                               AND COALESCE(version_metadata->'academic_review'->>'evidence' ~ '[^[:space:]]', false)
                           )
                           OR (
                               asset_metadata->'academic_review'->>'status' = 'approved_for_academic_work'
                               AND COALESCE(asset_metadata->'academic_review'->>'evidence' ~ '[^[:space:]]', false)
                           )
                       )
                       AND asset_status NOT IN ('restricted', 'prohibited')
                       AND version_status NOT IN ('restricted', 'prohibited')
                   )
               )
           FROM states
       )
$$;

INSERT INTO medical_rag.schema_migrations (version, name) VALUES (7, 'academic_authorization_contract');
\endif
COMMIT;
