\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_test', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Academic processing migration requires a disposable V2 test or staging database';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 6
) AS apply_migration \gset
\if :apply_migration
CREATE FUNCTION pharma.academic_evidence_allowed(
    asset_metadata jsonb, version_metadata jsonb,
    asset_status medical_rag.permission_status, version_status medical_rag.permission_status,
    mapping jsonb, synthetic boolean
) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT medical_rag.academic_pair_unblocked(
               asset_metadata, version_metadata, asset_status, version_status,
               mapping->'authorization', mapping
           ) AND (
               synthetic
               OR medical_rag.standing_academic_authorization(mapping->'authorization')
               OR medical_rag.standing_academic_authorization(
                   COALESCE(asset_metadata->'academic_authorization', version_metadata->'academic_authorization')
               )
               OR (asset_status = 'allowed' AND version_status = 'allowed')
               OR COALESCE(
                   mapping->'authorization'->>'authority_reference' ~ '[^[:space:]]'
                   AND mapping->'authorization'->>'scope_reference' ~ '[^[:space:]]'
                   AND mapping->'authorization'->>'approved_on' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
                   AND pg_input_is_valid(mapping->'authorization'->>'approved_on', 'date'), false
               )
           )
$$;

CREATE OR REPLACE VIEW pharma.research_evidence WITH (security_barrier = true) AS
SELECT o.*, b.synthetic, d.issuer_id, src.source_key, d.id AS document_id, v.id AS version_id,
       v.edition_label, a.id AS asset_id, a.storage_uri AS source_asset,
       encode(a.sha256, 'hex') AS source_sha256, s.name AS source_section, s.role,
       s.physical_page, s.printed_page, s.header_row, s.date_evidence, s.header_cells, s.masthead_cells
FROM pharma.observations o
JOIN pharma.source_sections s ON s.id = o.section_id
JOIN pharma.import_batches b ON b.id = s.batch_id
JOIN medical_rag.document_assets a ON a.id = b.asset_id
JOIN medical_rag.document_versions v ON v.id = a.version_id
JOIN medical_rag.documents d ON d.id = v.document_id
JOIN medical_rag.sources src ON src.id = d.issuer_id
WHERE b.completed_at IS NOT NULL AND b.review_state = 'approved'
  AND o.review_state IN ('reviewed', 'unresolved')
  AND pharma.academic_evidence_allowed(a.academic_metadata, v.academic_metadata,
                                       a.use_status, v.use_status, b.mapping, b.synthetic);
INSERT INTO medical_rag.schema_migrations (version, name) VALUES (6, 'pharma_academic_processing');
\endif
COMMIT;
