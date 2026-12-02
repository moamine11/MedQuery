\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_v2', 'medical_rag_v2_rehearsal') THEN
        RAISE EXCEPTION 'Baseline validation requires an isolated V2 destination';
    END IF;
END;
$$;
SET LOCAL search_path = medical_rag, public;
SELECT jsonb_pretty(jsonb_build_object(
    'database', current_database(),
    'counts', jsonb_build_object(
        'documents', (SELECT count(*) FROM documents),
        'pdf_assets', (SELECT count(*) FROM document_assets WHERE media_type = 'application/pdf'),
        'extracted_pages', (SELECT count(*) FROM extracted_pages),
        'chunks', (SELECT count(*) FROM chunks),
        'chunk_spans', (SELECT count(*) FROM chunk_spans),
        'chunk_embeddings', (SELECT count(*) FROM chunk_embeddings),
        'clinical_reviews', (SELECT count(*) FROM clinical_reviews),
        'retrievable_chunks', (SELECT count(*) FROM retrievable_chunks),
        'retrievable_embeddings', (SELECT count(*) FROM retrievable_embeddings),
        'retrievable_citations', (SELECT count(*) FROM retrievable_citations)
    ),
    'migrations', (SELECT jsonb_agg(jsonb_build_array(version, name) ORDER BY version) FROM schema_migrations),
    'extensions', (
        SELECT jsonb_object_agg(e.extname, jsonb_build_array(e.extversion, n.nspname))
        FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
    ),
    'models', (
        SELECT jsonb_agg(to_jsonb(m) - 'created_at' ORDER BY id) FROM embedding_models m
    ),
    'vector_layout', (
        SELECT jsonb_build_object(
            'min_dims', min(vector_dims(embedding)), 'max_dims', max(vector_dims(embedding)),
            'min_norm', min(vector_norm(embedding)), 'max_norm', max(vector_norm(embedding)),
            'metrics', jsonb_agg(DISTINCT distance_metric), 'model_ids', jsonb_agg(DISTINCT model_id)
        ) FROM chunk_embeddings
    ),
    'chunks_without_exactly_one_embedding', (
        SELECT count(*) FROM chunks c
        WHERE (SELECT count(*) FROM chunk_embeddings e WHERE e.chunk_id = c.id) <> 1
    ),
    'chunks_without_citations', (
        SELECT count(*) FROM chunks c WHERE NOT EXISTS (SELECT FROM chunk_spans s WHERE s.chunk_id = c.id)
    ),
    'version_permissions', (
        SELECT jsonb_agg(to_jsonb(v) ORDER BY status, use_status, external_embedding_status)
        FROM (
            SELECT status, use_status, external_embedding_status, count(*)
            FROM document_versions GROUP BY 1, 2, 3
        ) v
    ),
    'asset_permissions', (
        SELECT jsonb_agg(to_jsonb(a) ORDER BY use_status, external_embedding_status)
        FROM (
            SELECT use_status, external_embedding_status, count(*) FROM document_assets GROUP BY 1, 2
        ) a
    ),
    'allowed_extractions', (
        SELECT count(*) FROM extraction_permissions WHERE retrieval_allowed OR external_embedding_allowed
    ),
    'extraction_status', (
        SELECT jsonb_agg(to_jsonb(e) ORDER BY status, is_selected)
        FROM (SELECT status, is_selected, count(*) FROM extractions GROUP BY 1, 2) e
    ),
    'schema_objects', (
        SELECT jsonb_object_agg(kind, total) FROM (
            SELECT relkind AS kind, count(*) AS total FROM pg_class
            WHERE relnamespace = 'medical_rag'::regnamespace GROUP BY relkind
        ) totals
    ),
    'constraints', (
        SELECT jsonb_object_agg(kind, total) FROM (
            SELECT contype AS kind, count(*) AS total FROM pg_constraint
            WHERE connamespace = 'medical_rag'::regnamespace GROUP BY contype
        ) totals
    ),
    'unvalidated_constraints', (
        SELECT count(*) FROM pg_constraint WHERE connamespace = 'medical_rag'::regnamespace AND NOT convalidated
    ),
    'unusable_indexes', (
        SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid = i.indrelid
        WHERE c.relnamespace = 'medical_rag'::regnamespace AND NOT (i.indisvalid AND i.indisready AND i.indislive)
    ),
    'trigger_count', (
        SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        WHERE c.relnamespace = 'medical_rag'::regnamespace AND NOT t.tgisinternal AND t.tgenabled = 'O'
    ),
    'views', (
        SELECT jsonb_object_agg(relname, coalesce(to_jsonb(reloptions), '[]'::jsonb))
        FROM pg_class WHERE relkind = 'v' AND relnamespace = 'medical_rag'::regnamespace
    ),
    'assets', (
        SELECT jsonb_agg(jsonb_build_array(a.storage_uri, encode(a.sha256, 'hex'), a.byte_size, a.role)
                         ORDER BY a.storage_uri COLLATE "C")
        FROM document_assets a
    )
));
COMMIT;
