-- MedQuery R1 fast read-only serving layer (keeps corpus.* 100% immutable).
-- Run once after scripts/import_release.sh against medical_rag_v2_pharma_staging.
-- Materializes corpus.research (which enforces medical_rag.academic_pair_unblocked())
-- so exact cosine search runs in ~60-150 ms instead of ~184 s per query.

CREATE SCHEMA IF NOT EXISTS serving;
REVOKE ALL ON SCHEMA serving FROM PUBLIC;

DROP MATERIALIZED VIEW IF EXISTS serving.research_fast CASCADE;
CREATE MATERIALIZED VIEW serving.research_fast AS
SELECT
  r.id AS chunk_id,
  r.sha AS asset_sha256,
  r.digest,
  r.language,
  r.passage AS retrieval_text,
  r.embedding,
  r.document_key,
  r.title,
  r.publisher,
  CASE
    WHEN lower(coalesce(r.publisher, '')) IN ('has', 'haute autorité de santé', 'haute autorite de sante') THEN 'Haute Autorité de Santé (HAS)'
    WHEN lower(coalesce(r.publisher, '')) IN ('who', 'world health organization') THEN 'World Health Organization (WHO)'
    WHEN r.publisher ILIKE 'Ministère de la Santé (Algérie)%' THEN 'Ministère de la Santé (Algérie)'
    WHEN r.publisher IS NULL OR trim(r.publisher) = '' OR lower(r.publisher) = 'unknown' THEN 'Unknown'
    ELSE r.publisher
  END AS publisher_norm,
  r.evidence_role,
  r.currency,
  r.temporary,
  r.spans,
  c.payload->>'section_label' AS section_label,
  c.payload->>'heading' AS heading,
  (c.payload->>'ordinal')::int AS ordinal,
  c.payload->>'source_path' AS source_path,
  a.payload->>'edition_label' AS edition_label,
  a.payload->>'published_on' AS published_on,
  a.payload->>'specialty' AS specialty,
  a.payload->>'source_type' AS source_type
FROM corpus.research r
JOIN corpus.chunks c ON c.id = r.id
JOIN corpus.assets a ON a.sha = r.sha;

CREATE UNIQUE INDEX research_fast_id_idx ON serving.research_fast (chunk_id);
CREATE INDEX research_fast_lang_idx ON serving.research_fast (language);
CREATE INDEX research_fast_sha_idx ON serving.research_fast (asset_sha256);
CREATE INDEX research_fast_role_idx ON serving.research_fast (evidence_role);

DROP MATERIALIZED VIEW IF EXISTS serving.documents_fast CASCADE;
CREATE MATERIALIZED VIEW serving.documents_fast AS
WITH chunk_counts AS (
  SELECT asset_sha256 AS sha,
         count(*) AS research_chunk_count,
         array_agg(DISTINCT language ORDER BY language) AS research_languages
  FROM serving.research_fast
  GROUP BY asset_sha256
),
page_counts AS (
  SELECT sha, count(*) AS page_count
  FROM corpus.pages
  GROUP BY sha
)
SELECT
  d.sha,
  d.temporary,
  d.document_key,
  d.title,
  d.publisher,
  CASE
    WHEN lower(coalesce(d.publisher, '')) IN ('has', 'haute autorité de santé', 'haute autorite de sante') THEN 'Haute Autorité de Santé (HAS)'
    WHEN lower(coalesce(d.publisher, '')) IN ('who', 'world health organization') THEN 'World Health Organization (WHO)'
    WHEN d.publisher ILIKE 'Ministère de la Santé (Algérie)%' THEN 'Ministère de la Santé (Algérie)'
    WHEN d.publisher IS NULL OR trim(d.publisher) = '' OR lower(d.publisher) = 'unknown' THEN 'Unknown'
    ELSE d.publisher
  END AS publisher_norm,
  d.evidence_role,
  d.currency,
  d.published_on,
  d.specialty,
  d.source_type,
  a.payload->>'edition_label' AS edition_label,
  coalesce(pc.page_count, 0) AS page_count,
  coalesce(cc.research_chunk_count, 0) AS research_chunk_count,
  coalesce(cc.research_languages, ARRAY[]::text[]) AS research_languages
FROM corpus.documents d
JOIN corpus.assets a ON a.sha = d.sha
LEFT JOIN page_counts pc ON pc.sha = d.sha
LEFT JOIN chunk_counts cc ON cc.sha = d.sha
WHERE d.source_type <> 'workbook';

CREATE UNIQUE INDEX documents_fast_sha_idx ON serving.documents_fast (sha);
