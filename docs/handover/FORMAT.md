# MedQuery R1 data contract

## Restore from the private package

The ZIP contains a logical PostgreSQL backup. Its UTF-8 JSONL rows are also the portable export. No binary dump, extra DB snapshot, source PDFs or embedding weights are required to restore the data. Each physical line is one compact JSON object. Never pass these files through a text formatter that changes offsets, numbers or Unicode.

Use a dedicated container with no host ports. The fixed database name satisfies the repository migration guards. Run these commands in the unpacked package directory with Docker, Bash, OpenSSL and GNU coreutils. Verify the archive digest through the project owner's private channel first.

```bash
sha256sum -c SHA256SUMS
image=pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd
docker run -d --name mq-study --network none \
  -e POSTGRES_PASSWORD="$(openssl rand -hex 32)" "$image"
until docker exec -u postgres mq-study pg_isready -q; do sleep 1; done
docker exec -u postgres mq-study createdb medical_rag_v2_pharma_staging
bash scripts/import_release.sh mq-study .
docker exec -i -u postgres mq-study psql -X -v ON_ERROR_STOP=1 \
  -d medical_rag_v2_pharma_staging < tests/release_checks.sql
```

The importer refuses an existing project schema. It applies migrations 001–011, then creates and validates corpus in a single transaction. A failed data transaction can leave the foundation migrations. Diagnose errors before retrying in a fresh dedicated instance. The integration test changes eligibility only within a rolled-back transaction. It requires an isolated owner session. Maintain the existing staging instance unchanged.

## Tables and decisions

- core and temporary have the same assets, pages and chunks layout. SHA-256 is the asset key. Each asset stores policy inputs, a revision identifier, provenance, source aliases and classification. A PDF has a run, a logical key, and a page count. A workbook has a database identity and sheet references. Embedded historic metadata describes the original processing decision.
- pages uses asset_sha256 and physical_page. Blocks, normalization maps, review records, tables and figures remain nested. Unverified VLM evidence is in visual_candidates, keyed by candidate. The most expensive unselected OCR payloads remain in the controlled archive. Uncited NULs become one replacement character each. Cited NULs fail import preparation.
- chunks uses chunk_id and asset_sha256. Each row contains its vector, text_hash, model fingerprint, input digest, token count, retrieval_text, source spans, decision and overlapping reasons. PostgreSQL stores the vector separately and keeps the remaining fields in payload. model.json describes the exact encoder.
- research is one accepted representative per exact string. alias preserves another accepted occurrence with its own provenance. review includes uncertain text or context. excluded records out-of-scope languages. Neither held group appears in corpus.research or corpus.citations. Join the latter by digest to see all accepted origins. A revoked representative disappears immediately. Rebuild the revision to nominate a replacement.
- core/sheets.jsonl embeds the parent import batch. core/observations.jsonl links section_id to the sheet id and preserves original typed cells, field locations, event metadata, recorded status, unresolved review state, deterministic search keys and flags. Repeated keys across snapshots are retained. Ingredient matches do not establish product equivalence.
- statistics.json reports overlapping flags and disjoint outcomes. For assets, logical keys and pages the order is research, alias, review, excluded and uncited. Count each unit once at its highest reachable state. An uncited unit has no stored passage. Asset roles are catalogue descriptors. All currency remains unverified.

## Revised academic decision

The owner's R1 finalization instruction authorizes local consolidation and research visibility for positively eligible, quality-screened records. This is a new decision distinct from the frozen extraction approvals. R1 binds the audited handover digest, selection and approval hashes to local source bytes. It validates baseline metadata and text, span coordinates, vector bytes and input hashes against a read-only staging snapshot. The owner declaration supplies the batch fallback. The checked asset payload is the R1 inventory. The builder reuses the storage invariant validator and creates an isolated research schema because the original loader expects external inventory records and mutable extraction versions. Original decisions, use labels and denials remain intact. No historical approval or clinical state is updated.

The application checks positive Python eligibility before export. SQL uses the canonical migration 009 policy on stored asset, version and batch inputs. This is a private frozen snapshot. A later change in authorization requires revocation in each copy and rebuilding or retiring affected artifacts. Do not grant broad table access to a retrieval service. Limit its read role to USAGE on corpus and SELECT on research and citations. Owner-only raw data, structured review and observation interfaces require separate curator access. The observation audit is outside clinical and reviewed pharmaceutical serving.

## Citation example

```sql
WITH hit AS (
  SELECT digest FROM corpus.research WHERE language='fr' ORDER BY id LIMIT 1
)
SELECT c.sha, c.span->>'physical_page' AS page, c.span->'bbox' AS box,
 substring(p.payload->>'source_text' FROM (c.span->>'char_start')::int + 1
  FOR (c.span->>'char_end')::int - (c.span->>'char_start')::int) AS cited
FROM hit JOIN corpus.citations c USING(digest)
JOIN corpus.pages p ON p.sha=c.sha AND p.page_no=(c.span->>'physical_page')::int
ORDER BY c.id,(c.span->>'span_no')::int;
```

This local curator example reconstructs individual source slices. Never send its outputs to an external model. Use the repository README for pinned offline query encoding and extension instructions.
