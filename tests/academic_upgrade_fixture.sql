-- The isolated test runner loads this before migration 005.
INSERT INTO medical_rag.sources (source_key, name, kind)
VALUES ('academic-upgrade-fixture', 'Synthetic upgrade issuer', 'fixture');

INSERT INTO medical_rag.documents (issuer_id, identity_key, canonical_title, language_tag)
SELECT id, 'academic-upgrade-fixture', 'Synthetic upgrade reference', 'en'
FROM medical_rag.sources WHERE source_key = 'academic-upgrade-fixture';

INSERT INTO medical_rag.document_versions (document_id, revision_key, title_as_published)
SELECT id, 'upgrade-edition', canonical_title
FROM medical_rag.documents WHERE identity_key = 'academic-upgrade-fixture';

INSERT INTO medical_rag.document_assets (version_id, sha256, storage_uri, media_type, byte_size, role)
SELECT v.id, pg_catalog.sha256(convert_to(media.kind, 'UTF8')), 'upgrade-fixture/' || media.kind,
       media.mime, 100, 'primary'
FROM medical_rag.document_versions v
JOIN medical_rag.documents d ON d.id = v.document_id
CROSS JOIN (VALUES ('reviewed_pdf', 'application/pdf'),
                   ('xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')) media(kind, mime)
WHERE d.identity_key = 'academic-upgrade-fixture';

INSERT INTO pharma.import_batches (asset_id, source_kind, plan_sha256, mapping, synthetic, completed_at,
                                  review_state, reviewed_by, reviewed_at, review_note)
SELECT id, split_part(storage_uri, '/', 2), sha256, '{
    "authorization": {
        "authorization_status": "USER_AUTHORIZED",
        "authorization_basis": "SUPERVISOR_AUTHORIZATION",
        "usage_scope": "INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH",
        "academic_processing_allowed": true,
        "license_status": "An unfamiliar imprint has no licence metadata"
    }
}', false, now(), 'approved', 'Fixture reviewer', now(), 'Verified test rows'
FROM medical_rag.document_assets WHERE storage_uri LIKE 'upgrade-fixture/%';

INSERT INTO pharma.source_sections (batch_id, name, role, physical_page, header_row, header_cells, completed)
SELECT b.id, 'Fixture table', CASE b.source_kind WHEN 'reviewed_pdf' THEN 'essential_membership' ELSE 'main_registry' END,
       CASE WHEN b.source_kind = 'reviewed_pdf' THEN 1 END,
       CASE WHEN b.source_kind = 'xlsx' THEN 1 END, '{}', true
FROM pharma.import_batches b JOIN medical_rag.document_assets a ON a.id = b.asset_id
WHERE a.storage_uri LIKE 'upgrade-fixture/%';

INSERT INTO pharma.observations (section_id, source_row, cells, field_cells, dci_name, dci_key,
                                 review_state, issues, review_evidence)
SELECT s.id, 2, '{"A2":{"value":"Upgrade test ingredient"}}', '{"dci_name":"A2"}',
       'Upgrade test ingredient', 'upgrade test ingredient', 'reviewed', '{}', '{"reviewer":"Fixture reviewer"}'
FROM pharma.source_sections s JOIN pharma.import_batches b ON b.id = s.batch_id
JOIN medical_rag.document_assets a ON a.id = b.asset_id
WHERE a.storage_uri LIKE 'upgrade-fixture/%';

DO $$
BEGIN
    IF (SELECT array_agg(source_asset ORDER BY source_asset) FROM pharma.research_evidence
        WHERE dci_key = 'upgrade test ingredient') IS DISTINCT FROM ARRAY['upgrade-fixture/xlsx'] THEN
        RAISE EXCEPTION 'Upgrade fixture did not reproduce the migration 004 format disparity';
    END IF;
END
$$;
