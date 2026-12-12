-- R1 is a separate research snapshot. Never add its rows to clinical publication.
CREATE SCHEMA corpus;
REVOKE ALL ON SCHEMA corpus FROM PUBLIC;
SET LOCAL search_path=corpus,public;
CREATE TABLE assets (
 payload jsonb NOT NULL,
 sha text GENERATED ALWAYS AS (payload->>'sha') STORED PRIMARY KEY,
 temporary boolean GENERATED ALWAYS AS (coalesce((payload->>'temporary')::boolean,false)) STORED,
 CHECK ((payload->>'eligible') IS NOT DISTINCT FROM 'true')
);
CREATE VIEW eligible AS
 SELECT * FROM assets WHERE medical_rag.academic_pair_unblocked(
 payload->'asset',payload->'version',(payload->>'asset_status')::medical_rag.permission_status,
 (payload->>'version_status')::medical_rag.permission_status,payload->'batch')
 AND payload->>'eligible'='true';
CREATE TABLE pages (
 payload jsonb NOT NULL,
 sha text GENERATED ALWAYS AS (payload->>'asset_sha256') STORED REFERENCES assets ON DELETE CASCADE,
 page_no int GENERATED ALWAYS AS ((payload->>'physical_page')::int) STORED,
 PRIMARY KEY(sha,page_no)
);
CREATE TABLE chunks (
 payload jsonb NOT NULL,
 sha text GENERATED ALWAYS AS (payload->>'asset_sha256') STORED NOT NULL REFERENCES assets ON DELETE CASCADE,
 id text GENERATED ALWAYS AS (payload->>'chunk_id') STORED PRIMARY KEY,
 decision text GENERATED ALWAYS AS (payload->>'decision') STORED NOT NULL,
 digest text GENERATED ALWAYS AS (payload->>'text_hash') STORED NOT NULL,
 embedding vector(384) NOT NULL,
 CHECK (decision IN ('research','alias','review','excluded')),
 CHECK (decision NOT IN ('research','alias') OR
   (payload->>'language_tag' IN ('ar','fr','en') AND payload->'reasons'='[]'::jsonb AND
    jsonb_array_length(payload->'spans')>0) IS TRUE),
 CHECK (abs(vector_norm(embedding)-1)<0.001)
);
CREATE UNIQUE INDEX one_hit ON chunks(digest) WHERE decision='research';
CREATE INDEX chunk_asset ON chunks(sha);
CREATE INDEX chunk_digest ON chunks(digest);
CREATE TABLE sheets (
 payload jsonb NOT NULL,
 id bigint GENERATED ALWAYS AS ((payload->>'id')::bigint) STORED PRIMARY KEY,
 sha text GENERATED ALWAYS AS (payload->>'sha') STORED NOT NULL REFERENCES assets ON DELETE CASCADE
);
CREATE TABLE observations (
 payload jsonb NOT NULL,
 id bigint GENERATED ALWAYS AS ((payload->>'id')::bigint) STORED PRIMARY KEY,
 sheet bigint GENERATED ALWAYS AS ((payload->>'section_id')::bigint) STORED NOT NULL REFERENCES sheets ON DELETE CASCADE,
 CHECK ((payload->>'review_state'='unresolved' AND payload->>'verified'='false') IS TRUE)
);
CREATE INDEX dci_search ON observations ((payload#>>'{search,dci_name}'));
CREATE INDEX brand_search ON observations ((payload#>>'{search,brand_name}'));
CREATE VIEW documents AS
 SELECT sha,temporary,payload->>'logical' AS document_key,payload->>'title' AS title,
 payload->>'publisher' AS publisher,payload->>'evidence_role' AS evidence_role,
 payload->>'currency_status' AS currency,payload->>'published_on' AS published_on,
 payload->>'specialty' AS specialty,payload->>'source_type' AS source_type
 FROM eligible WHERE payload ? 'run';
CREATE VIEW research AS
 SELECT c.id,c.sha,c.digest,c.payload->>'language_tag' AS language,
 c.payload->>'retrieval_text' AS passage,c.embedding,d.document_key,d.title,d.publisher,
 d.evidence_role,d.currency,d.temporary,c.payload->'spans' AS spans
 FROM chunks c JOIN documents d USING(sha) WHERE c.decision='research';
CREATE VIEW citations AS
 SELECT c.digest,c.id,c.sha,d.title,d.evidence_role,d.temporary,s AS span
 FROM chunks c JOIN documents d USING(sha)
 CROSS JOIN LATERAL jsonb_array_elements(c.payload->'spans') s
 WHERE c.decision IN ('research','alias');
CREATE VIEW review_queue AS
 SELECT c.id,c.sha,c.payload->'reasons' AS reasons,c.payload->'spans' AS spans
 FROM chunks c JOIN eligible USING(sha) WHERE decision='review';
CREATE VIEW structured AS
 SELECT sha,page_no,p.payload->'tables' AS tables,p.payload->'figures' AS figures,
 p.payload->'blocks' AS blocks,p.payload->'reviews' AS reviews
 FROM pages p JOIN eligible USING(sha);
-- Only for approved curators. No role grant to pharma_research.
CREATE VIEW observation_audit AS
 SELECT o.id,s.sha,s.payload->>'name' AS sheet,o.payload->>'source_row' AS row_no,
 o.payload->'search' AS search,o.payload->'flags' AS flags,o.payload->>'review_state' AS review_state,
 o.payload->>'registration_status' AS recorded_status,o.payload->>'observation_date' AS observed,
 o.payload->>'dci_name' AS dci,o.payload->>'brand_name' AS brand,
 o.payload->>'strength_original' AS strength,o.payload->>'form' AS form,o.payload->'field_cells' AS locations
 FROM observations o JOIN sheets s ON s.id=o.sheet JOIN eligible a ON a.sha=s.sha
 WHERE o.payload->>'sha'=s.sha AND s.payload->>'completed'='true';
