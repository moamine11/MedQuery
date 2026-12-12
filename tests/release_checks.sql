-- Run against a freshly restored, isolated R1 database.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path=corpus,public;
SELECT decision,count(*) FROM chunks GROUP BY decision ORDER BY decision;
SELECT language,count(*) FROM research GROUP BY language ORDER BY language;
SELECT count(*) FROM citations;
SELECT count(*) FROM review_queue;
SELECT count(*) FROM structured;
SELECT count(*) FROM observation_audit WHERE review_state <> 'unresolved';
DO $$
DECLARE h text;
BEGIN
 IF (SELECT count(*) FROM research)<>(SELECT count(DISTINCT digest) FROM research)
 OR EXISTS (SELECT FROM research WHERE language NOT IN ('ar','fr','en') OR evidence_role IN ('historical','administrative'))
 OR EXISTS (SELECT FROM chunks c WHERE decision='alias' AND NOT EXISTS
 (SELECT FROM chunks k WHERE k.digest=c.digest AND k.decision='research'))
 OR EXISTS (SELECT FROM chunks WHERE payload->>'model' IS DISTINCT FROM '4f4ea1a52fe261bd2ba0dabb8b2edc11ba3670d602948fe1eac22079407a4892')
 THEN RAISE EXCEPTION 'release visibility or vector invariant'; END IF;
 SELECT sha INTO STRICT h FROM research LIMIT 1;
 UPDATE assets SET payload=jsonb_set(payload,'{asset,academic_authorization}','{"academic_processing_allowed":false}') WHERE sha=h;
 IF EXISTS (SELECT FROM research WHERE sha=h) OR EXISTS (SELECT FROM citations WHERE sha=h)
 THEN RAISE EXCEPTION 'denial leaked'; END IF;
 SELECT sha INTO STRICT h FROM sheets LIMIT 1;
 UPDATE assets SET payload=jsonb_set(payload,'{asset,academic_authorization}','{"academic_processing_allowed":false}') WHERE sha=h;
 IF EXISTS (SELECT FROM observation_audit WHERE sha=h) THEN RAISE EXCEPTION 'denied workbook'; END IF;
END $$;
ROLLBACK;
