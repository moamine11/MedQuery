\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_test', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Academic pharma migration requires a disposable V2 test or staging database';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 4
) AS apply_migration \gset
\if :apply_migration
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
  AND (
      b.synthetic
      OR (a.use_status = 'allowed' AND v.use_status = 'allowed')
      OR (
          b.source_kind = 'xlsx'
          AND a.use_status NOT IN ('restricted', 'prohibited')
          AND v.use_status NOT IN ('restricted', 'prohibited')
          AND (
              (
                  b.mapping->'authorization' @> '{
                      "authorization_status": "USER_AUTHORIZED",
                      "usage_scope": "INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH",
                      "academic_processing_allowed": true
                  }'::jsonb
                  AND b.mapping->'authorization'->>'authorization_basis'
                      IN ('PROJECT_OWNER_DECLARATION', 'SUPERVISOR_AUTHORIZATION')
              )
              OR (
                  btrim(b.mapping->'authorization'->>'authority_reference') <> ''
                  AND btrim(b.mapping->'authorization'->>'scope_reference') <> ''
                  AND b.mapping->'authorization'->>'approved_on' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
              )
          )
      )
  );
INSERT INTO medical_rag.schema_migrations (version, name) VALUES (4, 'academic_asset_authorization');
\endif
COMMIT;
