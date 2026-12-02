\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(730170001);
DO $$
BEGIN
    IF current_database() NOT IN ('medical_rag_test', 'medical_rag_v2_pharma_staging') THEN
        RAISE EXCEPTION 'Phase 3 migration requires a disposable V2 test or staging database';
    END IF;
END
$$;
SELECT NOT EXISTS (
    SELECT 1 FROM medical_rag.schema_migrations WHERE version = 3
) AS apply_migration \gset
\if :apply_migration
CREATE SCHEMA pharma;
REVOKE ALL ON SCHEMA pharma FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA pharma REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'pharma_research') THEN
        CREATE ROLE pharma_research NOLOGIN;
    END IF;
END
$$;

CREATE TABLE pharma.import_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    asset_id bigint NOT NULL REFERENCES medical_rag.document_assets,
    plan_sha256 medical_rag.sha256_digest NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('xlsx', 'reviewed_pdf')),
    synthetic boolean NOT NULL,
    mapping jsonb NOT NULL CHECK (jsonb_typeof(mapping) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    review_state text NOT NULL DEFAULT 'pending'
        CHECK (review_state IN ('pending', 'approved', 'rejected')),
    reviewed_by text,
    reviewed_at timestamptz,
    review_note text,
    UNIQUE (asset_id, plan_sha256),
    CHECK (review_state = 'pending' OR
        (completed_at IS NOT NULL AND reviewed_at IS NOT NULL
         AND reviewed_by <> '' AND review_note <> ''
         AND reviewed_by IS NOT NULL AND review_note IS NOT NULL))
);
CREATE UNIQUE INDEX pharma_one_approved_batch ON pharma.import_batches (asset_id)
    WHERE review_state = 'approved';

CREATE TABLE pharma.source_sections (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES pharma.import_batches,
    name text NOT NULL,
    role text NOT NULL CHECK (role IN ('main_registry', 'temporary_suspension', 'non_renewal',
        'withdrawal', 'registration_activity', 'availability_observation', 'essential_membership')),
    physical_page integer CHECK (physical_page > 0),
    printed_page text,
    header_row integer CHECK (header_row > 0),
    observed_on date,
    date_evidence jsonb,
    header_cells jsonb NOT NULL CHECK (jsonb_typeof(header_cells) = 'object'),
    masthead_cells jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(masthead_cells) = 'object'),
    last_committed_row integer NOT NULL DEFAULT 0 CHECK (last_committed_row >= 0),
    completed boolean NOT NULL DEFAULT false,
    UNIQUE NULLS NOT DISTINCT (batch_id, name, physical_page),
    CHECK ((observed_on IS NULL) = (date_evidence IS NULL)),
    CHECK ((physical_page IS NULL AND header_row IS NOT NULL AND role <> 'essential_membership')
        OR (physical_page IS NOT NULL AND header_row IS NULL AND role = 'essential_membership'))
);

-- These are search concepts scoped to an issuer and an actually observed name.
CREATE TABLE pharma.medicine_concepts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issuer_id bigint NOT NULL REFERENCES medical_rag.sources,
    name_key text NOT NULL CHECK (name_key <> ''),
    UNIQUE (issuer_id, name_key)
);

CREATE FUNCTION pharma.valid_cell_references(cells jsonb, fields jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT NOT EXISTS (
        SELECT FROM jsonb_each(fields) AS f(field, locator)
        WHERE jsonb_typeof(locator) <> 'string' OR NOT cells ? (locator #>> '{}')
    )
$$;

CREATE TABLE pharma.observations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    section_id bigint NOT NULL REFERENCES pharma.source_sections,
    source_row integer NOT NULL CHECK (source_row > 0),
    cells jsonb NOT NULL CHECK (jsonb_typeof(cells) = 'object' AND cells <> '{}'::jsonb),
    field_cells jsonb NOT NULL CHECK (jsonb_typeof(field_cells) = 'object'),
    concept_id bigint REFERENCES pharma.medicine_concepts,
    dci_name text,
    dci_code text,
    dci_key text,
    brand_name text,
    brand_key text,
    brand_aliases text[] NOT NULL DEFAULT '{}',
    brand_alias_keys text[] NOT NULL DEFAULT '{}',
    registration_number text,
    registration_key text,
    form text,
    form_key text,
    strength_original text,
    strength_key text,
    strength_value numeric,
    strength_unit text,
    packaging text,
    registration_holder text,
    holder_country text,
    product_key medical_rag.sha256_digest,
    candidate_key medical_rag.sha256_digest,
    -- An edition observation and a dated event are independent.
    observation_date date,
    initial_registration_on date,
    final_registration_on date,
    event_on date,
    status_raw text,
    registration_status text CHECK (registration_status IN
        ('registered', 'suspended', 'non_renewed', 'withdrawn', 'unknown')),
    availability text,
    essential_list text,
    review_state text NOT NULL CHECK (review_state IN ('pending', 'reviewed', 'unresolved', 'rejected')),
    issues text[] NOT NULL,
    review_evidence jsonb,
    UNIQUE (section_id, source_row),
    CHECK (pharma.valid_cell_references(cells, field_cells)),
    CHECK (num_nonnulls(registration_status, availability, essential_list) <= 1),
    CHECK (review_state <> 'reviewed' OR review_evidence IS NOT NULL),
    CHECK (essential_list IS NULL OR
        (review_evidence IS NOT NULL AND review_state IN ('reviewed', 'rejected')))
);
CREATE INDEX pharma_registration_lookup ON pharma.observations (registration_key, observation_date)
    WHERE registration_key IS NOT NULL;
CREATE INDEX pharma_candidate_lookup ON pharma.observations (candidate_key)
    WHERE candidate_key IS NOT NULL;
CREATE INDEX pharma_dci_lookup ON pharma.observations (dci_key);
CREATE INDEX pharma_brand_lookup ON pharma.observations (brand_key);
CREATE INDEX pharma_brand_alias_lookup ON pharma.observations USING gin (brand_alias_keys);
CREATE INDEX pharma_form_strength_lookup ON pharma.observations (form_key, strength_key);

CREATE VIEW pharma.research_evidence WITH (security_barrier = true) AS
SELECT o.*, b.synthetic, d.issuer_id, src.source_key, d.id AS document_id, v.id AS version_id,
       v.edition_label, a.id AS asset_id, a.storage_uri AS source_asset,
       encode(a.sha256, 'hex') AS source_sha256, s.name AS source_section, s.role,
       s.physical_page, s.printed_page, s.header_row, s.date_evidence, s.header_cells, s.masthead_cells
FROM pharma.observations o
JOIN pharma.source_sections s ON s.id = o.section_id
JOIN pharma.import_batches b ON b.id = s.batch_id
JOIN medical_rag.document_assets a ON a.id = b.asset_id
JOIN medical_rag.document_versions v ON v.id = a.version_id
JOIN medical_rag.documents d ON d.id = v.document_id
JOIN medical_rag.sources src ON src.id = d.issuer_id
WHERE b.completed_at IS NOT NULL AND b.review_state = 'approved'
  AND o.review_state IN ('reviewed', 'unresolved')
  AND (b.synthetic OR (a.use_status = 'allowed' AND v.use_status = 'allowed'));

GRANT USAGE ON SCHEMA pharma TO pharma_research;
GRANT SELECT ON pharma.research_evidence TO pharma_research;
INSERT INTO medical_rag.schema_migrations (version, name) VALUES (3, 'v2_pharma');
\endif
COMMIT;
