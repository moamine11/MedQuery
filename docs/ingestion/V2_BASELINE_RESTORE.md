# V2 Phase 0 database isolation and restore

Completed 1 December 2026 from the approved Phase 0 plan. The repository started on `nlp-dev` at `5a5e421`. The persistent target is `medical_rag_v2` at `127.0.0.1:5434`. Both disposable databases were removed after validation.

## Results

| Baseline measurement | Expected | Restored V2 | Recovery rehearsal |
| --- | ---: | ---: | ---: |
| Documents | 96 | 96 | 96 |
| PDF assets | 98 | 98 | 98 |
| Extracted pages | 6,884 | 6,884 | 6,884 |
| Chunks | 14,610 | 14,610 | 14,610 |
| Citation spans | 104,385 | 104,385 | 104,385 |
| Embeddings | 14,610 | 14,610 | 14,610 |
| Staged versions with unknown use and external-embedding permissions | 96 | 96 | 96 |
| Clinical reviews | 0 | 0 | 0 |
| Rows in each authoritative retrieval view | 0 | 0 | 0 |

- The original 48,143,605-byte archive passed SHA-256 checks before and after the restore. The digest was `6c002b37c4cab9fcf1b0e60c5792659a2d03a03937c8cf1254b219fb95e502b6`. Its catalogue identifies PostgreSQL 17.12, custom format 1.16-0, and 220 entries. The catalogue had no ACL entries.
- PostgreSQL and client 17.12 used the locally cached digest-pinned pgvector image. The restored extensions were pgvector 0.8.7 in `public` and PL/pgSQL 1.0 in `pg_catalog`. The archive installed pgvector during restore.
- The schema matched a fresh application of migrations 001 and 002 byte for byte after excluding owners and ACLs. The V2 and rehearsal schema dumps also matched. The catalog had 23 tables including the migration ledger, 14 sequences, 69 valid and ready indexes, 139 validated constraints (41 foreign keys, 51 checks, 23 primary keys, 24 unique constraints), 13 enabled application triggers and five views. The three authoritative retrieval views retained their security barriers.
- The single model was local Hugging Face `intfloat/multilingual-e5-small` at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, with profile `e5_passage_v1`, 384 dimensions and cosine distance. The V1 embedding artifact and repo configuration agreed on mean pooling, L2 normalization, a 512-token limit and the `query: ` and `passage: ` prefixes. Every chunk had one embedding and at least one citation span. Stored vector norms ranged from 0.999999889679454 to 1.0000001061592265.
- All 98 restored asset URI, SHA-256, byte-size and role tuples matched the finalized V1 selection manifest. All 203 excluded URIs were absent. An initial digest-only exclusion check flagged seven matches. The manifest identifies all seven as exact-byte duplicates of selected therapeutic-guideline copies. The final check verified the exclusion reasons and the full URIs.
- All 98 assets retained unknown use and external-embedding permissions. There were 85 completed extractions, 11 staged extractions, zero selected extractions and zero rows with retrieval or external embedding allowed in `extraction_permissions`. The research helper required explicit opt-in. A query using an existing stored vector returned one staged hit with eight resolved citation spans through the V2 writer.
- The rehearsal's intentional end-of-stream error returned psql exit status 3 and left neither the application schema nor its pgvector extension. Retrying the original archive on the same database succeeded. Its 155,133 row fingerprints and all 14 sequence positions matched the persistent V2 database.
- All 62 repository tests passed. Database and loader integration tests used synthetic fixtures in the disposable migration reference database. The persistent `load-v2` entry point was exercised with a read-only test callback, including its dry-run path.

## Connection and isolation

| Setting | V2 value |
| --- | --- |
| Host and port | `127.0.0.1:5434` |
| Database | `medical_rag_v2` |
| Compose project and data volume | `medical-rag-v2` and `medical-rag-v2_postgres_data` |
| Ingestion command | `python -m ingestion load-v2` |
| Authentication | SCRAM over TCP on the local endpoint and peer for container administration |

The separate writer role is defined in [v2_writer_grants.sql](../../database/v2_writer_grants.sql). PostgreSQL owns the restored DDL. The writer can connect only to `medical_rag_v2` on this cluster and has the table and sequence permissions used by the existing loader, including cleanup of incomplete extraction output. The writer has no elevated role attributes or memberships and cannot create schema objects, edit the migration ledger, record clinical reviews or execute publication. The server rejected writer authentication attempts to the maintenance and rehearsal databases at the database access check.

[The guarded connection](../../database/v2_connection.py) rejects conflicting `PGHOST`, `PGHOSTADDR`, `PGPORT`, `PGDATABASE` or `PGUSER` settings before opening a connection. It supplies its own credentials and checks the authenticated database, role and cluster system identifier before handing a connection to the loader. The tests verified pre-connect rejection for V1 settings, post-connect rejection for the wrong identity, and use of the private password file even with legacy password variables present. Future V2 ingestion must use `load-v2`. The legacy `load` command retains the V1 connection behavior.

Metadata inspection showed the online host PostgreSQL 16 cluster at port 5432, the existing V1 container at port 5433 on `medical-rag_postgres_data`, and the separate V2 service at port 5434. No V1 database connection was opened. V1 settings, artifacts and source data were preserved. Phase 0 ended before candidate resolution. No new PDF or workbook ingestion or pharmaceutical migration ran.

## Commands for restoring and validating

Run from the repository root. These commands document creation of an empty V2 cluster and disposable databases. The persistent V2 installation already exists. Run rehearsal commands on a fresh disposable database and direct new evidence to its own directory when repeating a rehearsal.

### 1. Inspect the environment and archive

```bash
git status --short
git log -1 --oneline
pg_lsclusters
ss -ltn
docker ps --filter name=medical-rag --format '{{.Names}} {{.Ports}}'
docker image inspect pgvector/pgvector:pg17 --format '{{.Id}} {{json .RepoDigests}}'
# Inspect .env key names only.
sed -n 's/=.*//p' .env
(cd backups && sha256sum -c medical_rag_v1.dump.sha256)
stat -c '%s bytes' backups/medical_rag_v1.dump
/usr/lib/postgresql/16/bin/pg_restore --version
/usr/lib/postgresql/16/bin/pg_restore --list backups/medical_rag_v1.dump
```

The 16.15 client reported `unsupported version (1.16) in file header`. The 17.12 client read the same archive from a read-only mount with networking disabled.

```bash
image=pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd
install -d -m 700 backups/v2-phase0
docker run --rm --network none "$image" pg_restore --version
docker run --rm --network none \
  --mount "type=bind,src=$PWD/backups/medical_rag_v1.dump,dst=/archive.dump,readonly" \
  "$image" pg_restore --list /archive.dump > backups/v2-phase0/archive-toc.txt
```

The restore used the repository's V1 [setup guide](TEAMMATE_DATABASE_SETUP.md) and adapted its full-archive procedure to a separate cluster. The restore flags follow the [PostgreSQL 17 pg_restore reference](https://www.postgresql.org/docs/17/app-pgrestore.html).

### 2. Initialize and restore V2

Credentials are kept in mode-0600 files under the Git-ignored `secrets/phase0-v2/` directory. The PostgreSQL role password was supplied through stdin. A local scan confirmed that both generated passwords were distinct and neither occurred in Git-visible files or the Phase 0 evidence.

```bash
set -euo pipefail
install -d -m 700 secrets/phase0-v2
(
  umask 077
  set -o noclobber
  openssl rand -hex 32 > secrets/phase0-v2/admin-password
  openssl rand -hex 32 > secrets/phase0-v2/writer-password
)
docker compose --env-file /dev/null -f compose.v2.yaml up -d --wait
v2=(docker compose --env-file /dev/null -f compose.v2.yaml exec -T -u postgres postgres)
"${v2[@]}" psql -X -U postgres -d postgres -v ON_ERROR_STOP=1 <<'SQL'
SELECT version();
CREATE ROLE medical_rag_v2_writer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE DATABASE medical_rag_v2 WITH TEMPLATE template0 OWNER postgres;
REVOKE CONNECT ON DATABASE postgres, template0, template1 FROM PUBLIC;
REVOKE ALL ON DATABASE medical_rag_v2 FROM PUBLIC;
SQL
(umask 077
 "${v2[@]}" psql -XAt -U postgres -d postgres -v ON_ERROR_STOP=1 \
   -c 'SELECT system_identifier FROM pg_control_system()' > secrets/phase0-v2/system-identifier
)
{
  printf "ALTER ROLE medical_rag_v2_writer PASSWORD '"
  tr -d '\n' < secrets/phase0-v2/writer-password
  printf "';\n"
} | "${v2[@]}" psql -X -U postgres -d postgres -v ON_ERROR_STOP=1

"${v2[@]}" pg_restore --host=/var/run/postgresql --username=postgres --dbname=medical_rag_v2 \
  --no-owner --no-privileges --single-transaction --exit-on-error --verbose \
  < backups/medical_rag_v1.dump > backups/v2-phase0/restore-v2.txt 2>&1
"${v2[@]}" psql -X -U postgres -d medical_rag_v2 -v ON_ERROR_STOP=1 -c 'ANALYZE;'
"${v2[@]}" psql -X -U postgres -d medical_rag_v2 < database/v2_writer_grants.sql
```

The archive was restored into the empty database before applying V2-specific access grants. The restore named the destination explicitly and omitted `--create`, so the archived V1 database name was never used as a destination.

### 3. Exercise rollback and retry

```bash
"${v2[@]}" psql -X -U postgres -d postgres -v ON_ERROR_STOP=1 \
  -c 'CREATE DATABASE medical_rag_v2_rehearsal WITH TEMPLATE template0 OWNER postgres' \
  -c 'REVOKE ALL ON DATABASE medical_rag_v2_rehearsal FROM PUBLIC'
set +e
{
  "${v2[@]}" pg_restore --file=- --no-owner --no-privileges < backups/medical_rag_v1.dump &&
  printf '\nSELECT 1 / 0;\n'
} | "${v2[@]}" psql -X -U postgres -d medical_rag_v2_rehearsal \
  -v ON_ERROR_STOP=1 --single-transaction --file=- \
  > backups/v2-phase0/rehearsal-injected-failure.txt 2>&1
statuses=("${PIPESTATUS[@]}")
set -e
[[ ${statuses[0]} == 0 && ${statuses[1]} == 3 ]]
rg -q 'division by zero' backups/v2-phase0/rehearsal-injected-failure.txt
"${v2[@]}" psql -XAt -U postgres -d medical_rag_v2_rehearsal -v ON_ERROR_STOP=1 \
  -c "SELECT to_regnamespace('medical_rag') IS NULL,
             NOT EXISTS (SELECT FROM pg_extension WHERE extname='vector')" \
  > backups/v2-phase0/rehearsal-rollback.txt
rg -qx 't\|t' backups/v2-phase0/rehearsal-rollback.txt
"${v2[@]}" pg_restore --host=/var/run/postgresql --username=postgres --dbname=medical_rag_v2_rehearsal \
  --no-owner --no-privileges --single-transaction --exit-on-error --verbose \
  < backups/medical_rag_v1.dump > backups/v2-phase0/rehearsal-restore.txt 2>&1
```

### 4. Validate the schema, content and fingerprints

```bash
out=backups/v2-phase0
"${v2[@]}" psql -X -U postgres -d postgres -v ON_ERROR_STOP=1 \
  -c 'CREATE DATABASE medical_rag_v2_schema_check WITH TEMPLATE template0 OWNER postgres' \
  -c 'REVOKE ALL ON DATABASE medical_rag_v2_schema_check FROM PUBLIC'
cat database/migrations/[0-9]*.sql | "${v2[@]}" psql -X -U postgres \
  -d medical_rag_v2_schema_check -v ON_ERROR_STOP=1 > "$out/migration-reference-build.txt"

for target in medical_rag_v2 medical_rag_v2_rehearsal; do
  label=baseline-rows
  if [[ $target == medical_rag_v2_rehearsal ]]; then label=rehearsal-rows; fi
  "${v2[@]}" psql -XqAt -U postgres -d "$target" -f - \
    < database/v2_baseline_validation.sql > "$out/$target.json"
  "${v2[@]}" psql -Xq -U postgres -d "$target" -f - \
    < database/v2_baseline_fingerprints.sql > "$out/$label.csv"
  "${v2[@]}" pg_dump --host=/var/run/postgresql --username=postgres --dbname="$target" \
    --schema-only --no-owner --no-privileges --restrict-key=MedQueryV2Phase0 \
    > "$out/$label-schema.sql"
  "${v2[@]}" psql -XqAt -F ',' -U postgres -d "$target" -v ON_ERROR_STOP=1 \
    > "$out/$target-sequences.csv" <<'SQL'
SELECT format('SELECT %L, last_value, is_called FROM %I.%I', sequencename, schemaname, sequencename)
FROM pg_sequences WHERE schemaname = 'medical_rag' ORDER BY sequencename COLLATE "C"
\gexec
SQL
done
"${v2[@]}" pg_dump --host=/var/run/postgresql --username=postgres --dbname=medical_rag_v2_schema_check \
  --schema-only --no-owner --no-privileges --restrict-key=MedQueryV2Phase0 \
  > "$out/migration-reference-schema.sql"
cmp "$out/baseline-rows-schema.sql" "$out/migration-reference-schema.sql"
cmp "$out/baseline-rows-schema.sql" "$out/rehearsal-rows-schema.sql"
cmp "$out/baseline-rows.csv" "$out/rehearsal-rows.csv"
cmp "$out/medical_rag_v2-sequences.csv" "$out/medical_rag_v2_rehearsal-sequences.csv"
sha256sum "$out"/{baseline-rows,rehearsal-rows}.csv "$out"/*-schema.sql "$out"/*-sequences.csv
.venv/bin/python -m database.verify_v2_baseline "$out" data/ingestion/phase9/results
sha256sum data/ingestion/phase9/results/{manifests/extraction_selection_manifest.json,embed/embedding_model.json}
```

The fingerprint SQL reads one repeatable-read snapshot. Each row has a table name, a JSON array of primary-key values in index key order, and a SHA-256 of the full canonical row. It fixes the session encoding and serialization settings and uses pgvector's binary representation for embeddings. The empty clinical review table contributes zero row fingerprints. Its existence and count are covered by the schema and validation reports.

The frozen CSV SHA-256 is `f836a66740e0032f9ebd2e861678056c21fff92538fafb1acfdd6179391887fc`. For incremental validation, export a **new** CSV with the same SQL and compare by `(relation, primary_key)`. A missing baseline key or a changed hash identifies an existing row to investigate. Keys present only in the later export identify additions. Sequence positions are recorded separately because they are expected to advance during later writes.

### 5. Check access and clean up the disposable databases

```bash
.venv/bin/python -m unittest discover -s tests -p test_v2_connection.py -v
# Expected result is a nonzero exit before any connection or input reads.
PGDATABASE=medical_rag PGPORT=5433 .venv/bin/python -m ingestion load-v2 \
  --manifest /unused --extract-dir /unused --chunk-dir /unused --embed-dir /unused --dry-run
```

The live check called `database.v2_connection.connect_v2()` with legacy password variables set, tested `has_database_privilege`, `has_schema_privilege`, `has_table_privilege`, `has_sequence_privilege` and `has_function_privilege`, and tested server rejection of the writer to `postgres` and the rehearsal database on port 5434. The administrator query checked `pg_hba_file_rules` for peer/SCRAM and returned only booleans from the verifier-format check in `pg_authid`. The full suite used `unittest` discovery after patching `database.connection.connect` to the disposable migration reference database at the fixed V2 endpoint and verifying its server identity. The read-only CLI test replaced the loader callback with a query of `current_database()` and `current_user`.

```bash
"${v2[@]}" psql -X -U postgres -d postgres -v ON_ERROR_STOP=1 \
  -c 'DROP DATABASE medical_rag_v2_rehearsal' \
  -c 'DROP DATABASE medical_rag_v2_schema_check' \
  -c 'SELECT datname FROM pg_database ORDER BY datname'
(cd backups && sha256sum -c medical_rag_v1.dump.sha256)
"${v2[@]}" psql -Xq -U postgres -d medical_rag_v2 -f - \
  < database/v2_baseline_fingerprints.sql | cmp backups/v2-phase0/baseline-rows.csv -
docker compose --env-file /dev/null -f compose.v2.yaml ps
git diff --check
```

## Local evidence

The evidence is in Git-ignored `backups/v2-phase0/`. The validation JSON contains the selected local asset URIs and digests.

| Evidence files | Contents |
| --- | --- |
| `backup-checksum.txt`, `backup-checksum-final.txt`, `pg16-client.txt`, `archive-toc.txt` | Archive integrity, incompatible client error and compatible client catalogue |
| `isolation.txt`, `provision.txt`, `writer-grants.txt`, `permissions.txt`, `guard-tests.txt`, `guard-cli-rejection.txt` | Endpoints, separate volumes, role settings and destination rejection |
| `restore-v2.txt`, `rehearsal-injected-failure.txt`, `rehearsal-rollback.txt`, `rehearsal-restore.txt`, `disposable-cleanup.txt` | Restore, forced transaction failure, rollback verification, retry and cleanup |
| `medical_rag_v2.json`, `medical_rag_v2_rehearsal.json`, `assertions.txt`, `input-artifact-checksums.txt`, `retrieval-smoke.txt`, `test-suite.txt` | Catalog, content, manifest, model, retrieval and test results |
| `baseline-rows.csv`, `rehearsal-rows.csv`, `*-schema.sql`, `*-sequences.csv`, `comparison.txt`, `final-live-baseline.txt` | Baseline and rehearsal fingerprints, matching schema and sequence snapshots, digests and final live comparison |
