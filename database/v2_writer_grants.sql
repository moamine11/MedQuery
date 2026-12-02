\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'medical_rag_v2' THEN
        RAISE EXCEPTION 'V2 writer grants require medical_rag_v2';
    END IF;
END;
$$;

GRANT CONNECT ON DATABASE medical_rag_v2 TO medical_rag_v2_writer;
GRANT USAGE ON SCHEMA medical_rag TO medical_rag_v2_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA medical_rag TO medical_rag_v2_writer;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA medical_rag TO medical_rag_v2_writer;
GRANT INSERT ON medical_rag.sources, medical_rag.documents, medical_rag.document_identifiers,
    medical_rag.document_categories, medical_rag.document_versions, medical_rag.version_countries,
    medical_rag.medical_topics, medical_rag.version_topics, medical_rag.version_applicability,
    medical_rag.document_assets, medical_rag.ingestion_attempts, medical_rag.embedding_models,
    medical_rag.extractions, medical_rag.extraction_assets, medical_rag.extracted_pages,
    medical_rag.sections, medical_rag.extracted_tables, medical_rag.chunks, medical_rag.chunk_spans,
    medical_rag.chunk_embeddings TO medical_rag_v2_writer;
GRANT UPDATE ON medical_rag.sources, medical_rag.documents, medical_rag.document_identifiers,
    medical_rag.document_versions, medical_rag.medical_topics, medical_rag.document_assets,
    medical_rag.embedding_models, medical_rag.extractions TO medical_rag_v2_writer;
GRANT DELETE ON medical_rag.chunk_embeddings, medical_rag.chunk_spans, medical_rag.chunks,
    medical_rag.extracted_tables, medical_rag.sections, medical_rag.extracted_pages,
    medical_rag.extraction_assets TO medical_rag_v2_writer;
REVOKE EXECUTE ON FUNCTION medical_rag.publish_extraction(bigint, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO medical_rag_v2_writer;
COMMIT;
