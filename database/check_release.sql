-- Fail on a partial or unauthorized full R1 snapshot.
-- Use set joins for full-snapshot checks even before autovacuum has statistics.
SET LOCAL enable_nestloop=off;
DO $$
BEGIN
 IF (SELECT count(*) FROM corpus.eligible)<>503
 OR (SELECT count(*) FROM corpus.documents)<>481
 OR (SELECT count(*) FROM corpus.pages)<>21113
 OR (SELECT count(*) FROM corpus.chunks)<>40378
 OR (SELECT count(*) FROM corpus.observation_audit)<>141367
 OR (SELECT count(*) FROM corpus.sheets)<>74
 OR (SELECT sum(jsonb_array_length(payload->'spans')) FROM corpus.chunks)<>293459
 OR EXISTS (SELECT FROM corpus.chunks c WHERE c.digest<>encode(sha256(convert_to(c.payload->>'retrieval_text','UTF8')),'hex')
 OR c.payload->>'input_sha256'<>encode(sha256(convert_to('passage: '||(c.payload->>'retrieval_text'),'UTF8')),'hex'))
 OR EXISTS (SELECT FROM corpus.chunks c CROSS JOIN LATERAL jsonb_array_elements(c.payload->'spans') s
 LEFT JOIN corpus.pages p ON c.sha=p.sha AND p.page_no=(s->>'physical_page')::int
 WHERE p.sha IS NULL OR (s->>'char_start')::int<0 OR (s->>'char_end')::int<=(s->>'char_start')::int)
 OR EXISTS (SELECT FROM medical_rag.retrievable_chunks)
 OR EXISTS (SELECT FROM pharma.research_evidence)
 THEN RAISE EXCEPTION 'R1 verification failed'; END IF;
END $$;
SET LOCAL enable_nestloop=on;
