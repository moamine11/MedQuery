\set ON_ERROR_STOP on
-- Academic policy contract v3 (third-audit correction).
--  * Applicable authorization is location-invariant: asset, version and batch authorization are
--    equivalent; descriptive legacy use_status labels never override any of them.
--  * Restrictions use a structured evidence model.  Only verified, scope-confirmed concrete
--    restrictions (or documented independent blockers) block; unresolved, malformed, unsupported,
--    contradictory or unmaterialized restriction data routes to review instead of being accepted
--    or discarded.  Descriptive licensing categories never block.
--  * academic_pair_state() returns eligible | review_required | blocked; academic_pair_unblocked()
--    keeps its signature for dependent views and is true only for eligible.
-- Historical migrations 001-008 are unchanged.
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag', 'medical_rag_test', 'medical_rag_v2_pharma_staging', 'medical_rag_v2') THEN
        RAISE EXCEPTION 'Academic policy contract v3 migration requires an explicitly selected MedQuery schema';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 9
) AS apply_migration \gset
\if :apply_migration
CREATE OR REPLACE FUNCTION medical_rag.academic_text_present(value jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT COALESCE(jsonb_typeof(value) = 'string' AND (value #>> '{}') ~ '[^[:space:]]', false)
$$;

CREATE OR REPLACE FUNCTION medical_rag.academic_restriction_state(item jsonb)
RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE
        WHEN item IS NULL OR jsonb_typeof(item) <> 'object' THEN 'invalid'
        WHEN NOT COALESCE(item->'code' IN (
            '"access_control"'::jsonb, '"clinical_safety"', '"clinical_currency"', '"confidentiality"',
            '"concrete_processing_restriction"', '"relevance"', '"scientific_reliability"', '"technical_integrity"'
        ), false) THEN 'invalid'
        WHEN item->'scope' IS DISTINCT FROM '"INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH"'::jsonb THEN 'invalid'
        WHEN NOT (medical_rag.academic_text_present(item->'basis') AND medical_rag.academic_text_present(item->'locator'))
            THEN 'invalid'
        WHEN item->'code' <> '"concrete_processing_restriction"'::jsonb THEN
            CASE
                WHEN item->'review_status' IS NOT NULL AND jsonb_typeof(item->'review_status') <> 'null'
                     AND item->'review_status' NOT IN ('"verified"'::jsonb, '"unverified"', '"disputed"') THEN 'invalid'
                WHEN item->'review_status' IN ('"unverified"'::jsonb, '"disputed"') THEN 'unresolved'
                ELSE 'confirmed'
            END
        WHEN NOT medical_rag.academic_text_present(item->'category') THEN 'invalid'
        WHEN NOT (
            jsonb_typeof(item->'evidence') = 'object'
            AND medical_rag.academic_text_present(item->'evidence'->'quote')
            AND medical_rag.academic_text_present(item->'evidence'->'source_locator')
            AND medical_rag.academic_text_present(item->'evidence'->'provenance')
        ) THEN 'invalid'
        WHEN NOT medical_rag.academic_text_present(item->'affected_asset') THEN 'invalid'
        WHEN NOT (
            jsonb_typeof(item->'affected_operations') = 'array'
            AND jsonb_array_length(item->'affected_operations') > 0
            AND NOT EXISTS (
                SELECT 1 FROM jsonb_array_elements(item->'affected_operations') AS op(value)
                WHERE op.value NOT IN (
                    '"all_internal_processing"'::jsonb, '"inspection"', '"extraction"', '"ocr"', '"normalization"',
                    '"segmentation"', '"indexing"', '"embedding"', '"internal_rag"', '"training"', '"evaluation"'
                )
            )
        ) THEN 'invalid'
        WHEN NOT COALESCE(item->'applicability' IN ('"confirmed"'::jsonb, '"unresolved"', '"not_applicable"'), false)
            THEN 'invalid'
        WHEN NOT COALESCE(item->'review_status' IN ('"verified"'::jsonb, '"unverified"', '"disputed"'), false)
            THEN 'invalid'
        WHEN item->'category' IN (
            '"generic_copyright"'::jsonb, '"missing_license"', '"redistribution_restriction"',
            '"commercial_use_restriction"', '"non_derivatives_sharing_condition"', '"attribution_requirement"',
            '"personal_use_download_terms"'
        ) THEN CASE WHEN item->'applicability' = '"confirmed"'::jsonb THEN 'invalid' ELSE 'descriptive' END
        WHEN item->'applicability' = '"not_applicable"'::jsonb THEN 'descriptive'
        WHEN item->'applicability' = '"confirmed"'::jsonb AND item->'review_status' = '"verified"'::jsonb THEN 'confirmed'
        ELSE 'unresolved'
    END
$$;

-- none | descriptive | review | confirmed
CREATE OR REPLACE FUNCTION medical_rag.academic_node_restriction_state(node jsonb)
RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT CASE
        WHEN node IS NULL OR jsonb_typeof(node) <> 'object' THEN 'none'
        WHEN NOT (node ? 'processing_restrictions') THEN
            CASE WHEN jsonb_typeof(node->'adapter_context'->'original_csv_row') = 'object' THEN 'review' ELSE 'none' END
        WHEN jsonb_typeof(node->'processing_restrictions') = 'null' THEN 'none'
        WHEN jsonb_typeof(node->'processing_restrictions') <> 'array' THEN 'review'
        ELSE (
            SELECT CASE
                WHEN bool_or(s.state = 'confirmed') THEN 'confirmed'
                WHEN bool_or(s.state IN ('unresolved', 'invalid')) THEN 'review'
                WHEN bool_or(s.state = 'descriptive') THEN 'descriptive'
                ELSE 'none'
            END
            FROM (
                SELECT medical_rag.academic_restriction_state(e.value) AS state
                FROM jsonb_array_elements(node->'processing_restrictions') AS e(value)
            ) AS s
        )
    END
$$;

CREATE OR REPLACE FUNCTION medical_rag.has_academic_restriction(metadata jsonb)
RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT medical_rag.academic_node_restriction_state(metadata) IN ('confirmed', 'review')
$$;

CREATE OR REPLACE FUNCTION medical_rag.academic_pair_state(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    batch_authorization jsonb DEFAULT NULL, batch_metadata jsonb DEFAULT NULL
) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    WITH s AS (
        SELECT
            medical_rag.academic_authorization_state(asset_metadata->'academic_authorization', false) AS asset_auth,
            medical_rag.academic_authorization_state(version_metadata->'academic_authorization', false) AS version_auth,
            medical_rag.academic_authorization_state(batch_authorization, true) AS batch_auth,
            ARRAY[
                medical_rag.academic_node_restriction_state(asset_metadata),
                medical_rag.academic_node_restriction_state(version_metadata),
                medical_rag.academic_node_restriction_state(batch_metadata)
            ] AS restrictions
    )
    SELECT CASE
        WHEN 'confirmed' = ANY (restrictions)
          OR 'denied' IN (asset_auth, version_auth, batch_auth)
          OR 'out_of_scope' IN (asset_auth, version_auth, batch_auth)
          OR asset_metadata->'academic_review'->'status' = '"declined"'::jsonb
          OR version_metadata->'academic_review'->'status' = '"declined"'::jsonb
            THEN 'blocked'
        WHEN 'review' = ANY (restrictions)
          OR 'malformed' IN (asset_auth, version_auth, batch_auth)
            THEN 'review_required'
        WHEN asset_auth = 'authorized'
          OR version_auth = 'authorized'
          OR batch_auth IN ('authorized', 'authorized_reference')
          OR (asset_status = 'allowed' AND version_status = 'allowed')
          OR (
              version_metadata->'academic_review'->'status' = '"approved_for_academic_work"'::jsonb
              AND medical_rag.academic_text_present(version_metadata->'academic_review'->'evidence')
          )
          OR (
              asset_metadata->'academic_review'->'status' = '"approved_for_academic_work"'::jsonb
              AND medical_rag.academic_text_present(asset_metadata->'academic_review'->'evidence')
          )
            THEN 'eligible'
        ELSE 'review_required'
    END
    FROM s
$$;

CREATE OR REPLACE FUNCTION medical_rag.academic_pair_unblocked(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    batch_authorization jsonb DEFAULT NULL, batch_metadata jsonb DEFAULT NULL
) RETURNS boolean LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
    SELECT medical_rag.academic_pair_state(
        asset_metadata, version_metadata, asset_status, version_status, batch_authorization, batch_metadata
    ) = 'eligible'
$$;

INSERT INTO medical_rag.schema_migrations (version, name) VALUES (9, 'academic_policy_contract_v3');
\endif
COMMIT;
