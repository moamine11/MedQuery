\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path=medical_rag,public;
SELECT row_to_json(t) FROM (
SELECT 'asset' kind,encode(a.sha256,'hex') sha,a.id,a.storage_uri,a.role,a.media_type,a.byte_size,
a.academic_metadata asset,v.academic_metadata version,a.use_status asset_status,v.use_status version_status,
v.id version_id,v.revision_key,v.published_on,v.edition_label,v.title_as_published title,v.official_url,
v.document_id,d.identity_key,d.translation_of_id,d.language_tag,s.name publisher,s.country_code,
ia.source_metadata meta,e.pipeline_version,
(SELECT array_agg(mt.label) FROM version_topics vt JOIN medical_topics mt ON mt.id=vt.topic_id WHERE vt.version_id=v.id) topics
FROM document_assets a JOIN document_versions v ON a.version_id=v.id JOIN documents d ON d.id=v.document_id
JOIN sources s ON s.id=d.issuer_id LEFT JOIN extractions e ON e.version_id=v.id
LEFT JOIN ingestion_attempts ia ON ia.extraction_id=e.id ORDER BY a.id) t;
SELECT json_build_array('page',encode(a.sha256,'hex'),p.page_index,encode(sha256(convert_to(p.source_text,'UTF8')),'hex'))
FROM extracted_pages p JOIN document_assets a ON a.id=p.asset_id;
SELECT json_build_array('chunk',encode(a.sha256,'hex'),encode(ce.input_sha256,'hex'),c.language_tag,
encode(sha256(vector_send(ce.embedding)),'hex'),s.spans)
FROM chunks c JOIN chunk_embeddings ce ON ce.chunk_id=c.id
JOIN (SELECT chunk_id,min(asset_id) aid,json_agg(json_build_array(page_index,char_start,char_end) ORDER BY span_no) spans
FROM chunk_spans cs JOIN extracted_pages ep ON ep.id=cs.page_id GROUP BY chunk_id)s ON s.chunk_id=c.id
JOIN document_assets a ON a.id=s.aid;
SELECT row_to_json(t) FROM (SELECT 'workbook' kind,b.* FROM pharma.import_batches b ORDER BY id)t;
SELECT row_to_json(t) FROM (SELECT 'sheet' kind,s.* FROM pharma.source_sections s ORDER BY id)t;
SELECT row_to_json(t) FROM (SELECT 'observation' kind,o.* FROM pharma.observations o ORDER BY id)t;
ROLLBACK;
