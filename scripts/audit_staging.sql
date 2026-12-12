\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = medical_rag, public;
SELECT current_database(), extversion AS pgvector FROM pg_extension WHERE extname='vector';
SELECT version FROM schema_migrations ORDER BY version;
SELECT count(*) AS pages, count(DISTINCT asset_id) AS assets,
       count(DISTINCT sha256) AS source_hashes, count(DISTINCT extraction_id) AS extractions,
       count(DISTINCT version_id) AS versions, count(DISTINCT document_id) AS documents
FROM extracted_pages p JOIN document_assets a ON a.id=p.asset_id
JOIN document_versions v ON v.id=a.version_id;
SELECT encode(sha256(convert_to(string_agg(h,'' ORDER BY h COLLATE "C"),'UTF8')),'hex') AS baseline_digest
FROM (SELECT DISTINCT encode(sha256,'hex') h FROM document_assets a
      JOIN extracted_pages p ON a.id=p.asset_id) x;
SELECT status,is_selected,count(*) FROM extractions GROUP BY 1,2;
SELECT language_tag,count(*) FROM chunks GROUP BY 1 ORDER BY 1;
SELECT count(*) AS chunks,count(DISTINCT retrieval_text) AS distinct_texts,
       count(*) FILTER (WHERE NOT EXISTS (SELECT FROM chunk_embeddings e WHERE e.chunk_id=c.id)
                        OR NOT EXISTS (SELECT FROM chunk_spans s WHERE s.chunk_id=c.id)) AS missing_links
FROM chunks c;
SELECT count(*) AS spans,count(*) FILTER (WHERE s.char_start<0 OR s.char_end<=s.char_start
       OR s.char_end>length(p.source_text)) AS invalid_offsets
FROM chunk_spans s JOIN extracted_pages p ON p.id=s.page_id;
SELECT model_name,model_revision,m.input_profile,m.dimensions,m.distance_metric,count(*) AS vectors,
       count(*) FILTER (WHERE abs(vector_norm(embedding)-1)>0.001) AS norm_errors
FROM chunk_embeddings JOIN embedding_models m ON m.id=model_id GROUP BY 1,2,3,4,5;
SELECT source_kind,review_state,synthetic,count(DISTINCT asset_id) AS assets,count(*) AS batches
FROM pharma.import_batches GROUP BY 1,2,3;
SELECT completed,count(*) FROM pharma.source_sections GROUP BY 1;
SELECT review_state,count(*) FROM pharma.observations GROUP BY 1;
SELECT (SELECT count(*) FROM clinical_reviews) AS reviews,
       (SELECT count(*) FROM retrievable_chunks) AS retrievable,
       (SELECT count(*) FROM retrievable_embeddings) AS vectors_visible,
       (SELECT count(*) FROM pharma.research_evidence) AS pharma_visible;
ROLLBACK;
