\set ON_ERROR_STOP on
\o /dev/null
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_v2', 'medical_rag_v2_rehearsal', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Fingerprints require an isolated V2 destination';
    END IF;
    IF EXISTS (
        SELECT FROM pg_class c
        WHERE c.relnamespace = 'medical_rag'::regnamespace AND c.relkind IN ('r', 'p')
          AND NOT EXISTS (SELECT FROM pg_index i WHERE i.indrelid = c.oid AND i.indisprimary)
    ) THEN
        RAISE EXCEPTION 'Every application table must have a primary key';
    END IF;
END;
$$;
SET LOCAL search_path = pg_catalog, public;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL DateStyle = 'ISO, YMD';
SET LOCAL IntervalStyle = 'iso_8601';
SET LOCAL extra_float_digits = 3;
SET LOCAL bytea_output = 'hex';
SET LOCAL client_encoding = 'UTF8';
\o
\echo relation,primary_key,sha256
SELECT format(
    'COPY (SELECT %L, jsonb_build_array(%s)::text COLLATE "C" AS row_key,
       encode(sha256(convert_to((%s)::text, ''UTF8'')), ''hex'')
       FROM medical_rag.%I AS t ORDER BY row_key) TO STDOUT WITH CSV',
    c.relname,
    string_agg(format('t.%I', a.attname), ', ' ORDER BY k.ordinality),
    CASE WHEN c.relname = 'chunk_embeddings'
         THEN 'to_jsonb(t) || jsonb_build_object(''embedding'', encode(public.vector_send(t.embedding), ''hex''))'
         ELSE 'to_jsonb(t)' END,
    c.relname
)
FROM pg_class c
JOIN pg_index i ON i.indrelid = c.oid AND i.indisprimary
CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum, ordinality)
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
WHERE c.relnamespace = 'medical_rag'::regnamespace
  AND c.relkind IN ('r', 'p') AND k.ordinality <= i.indnkeyatts
GROUP BY c.relname
ORDER BY c.relname COLLATE "C"
\gexec
\o /dev/null
COMMIT;
