#!/usr/bin/env bash
# Run the complete suite against a fresh pgvector database with no project mounts.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${PYTHON_BIN:-.venv/bin/python}"
test -x "$python_bin" || { echo "Set PYTHON_BIN to the project Python executable." >&2; exit 1; }

db_password=$(openssl rand -hex 24)
db_name=medical_rag_test
image=pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd
container=$(POSTGRES_PASSWORD="$db_password" docker run --detach --rm \
    --publish 127.0.0.1::5432 --tmpfs /var/lib/postgresql/data \
    --env POSTGRES_PASSWORD --env POSTGRES_USER=medical_rag_test \
    --env POSTGRES_DB="$db_name" --env 'POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256' "$image")
trap 'docker rm -f "$container" >/dev/null' EXIT

port=$(docker port "$container" 5432/tcp)
[[ $port =~ ^127\.0\.0\.1:([0-9]+)$ ]]
port=${BASH_REMATCH[1]}
[[ $port != 5433 && $port != 5434 ]]

# Ignore inherited libpq targets, services and credentials.
for variable in ${!PG@}; do unset "$variable"; done
export PGHOST=127.0.0.1 PGPORT="$port" PGDATABASE="$db_name"
export PGUSER=medical_rag_test PGPASSWORD="$db_password"
for attempt in {1..30}; do
    if docker exec "$container" pg_isready -h 127.0.0.1 -U "$PGUSER" -d "$PGDATABASE" >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

mapfile -t migrations < <(printf '%s\n' database/migrations/*.sql database/v2_migrations/*.sql | sort -t/ -k3,3)
for migration in "${migrations[@]}"; do
    if [[ ${MEDQUERY_TEST_UPGRADE:-0} == 1 && $migration == */005_academic_processing_decisions.sql ]]; then
        docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" \
            < tests/academic_upgrade_fixture.sql >/dev/null
    fi
    if [[ ${MEDQUERY_TEST_UPGRADE:-0} == 1 && $migration == */007_academic_authorization_contract.sql ]]; then
        pre007=$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" -c "
            SELECT medical_rag.academic_pair_unblocked('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown'),
                   medical_rag.academic_pair_unblocked('{}'::jsonb, '{\"processing_restrictions\": null}'::jsonb, 'unknown', 'unknown'),
                   pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown', '{}'::jsonb, true),
                   pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown', '{}'::jsonb, false);")
        [[ $pre007 == $'t|f|t|f' ]] || { echo "Expected 005/006 pre-upgrade gap, got: $pre007" >&2; exit 1; }
    fi
    docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" < "$migration" >/dev/null
done
if [[ ${MEDQUERY_TEST_UPGRADE:-0} == 1 ]]; then
    # Run the forward migrations again to verify ledger-protected idempotence.
    for replay in \
        database/migrations/005_academic_processing_decisions.sql \
        database/v2_migrations/006_pharma_academic_processing.sql \
        database/migrations/007_academic_authorization_contract.sql \
        database/v2_migrations/008_pharma_authorization_contract.sql \
        database/migrations/009_academic_policy_contract_v3.sql \
        database/v2_migrations/010_pharma_policy_contract_v3.sql \
        database/v2_migrations/011_pharma_strength_lookup_index.sql; do
        docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" \
            < "$replay" >/dev/null
    done
    post008=$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" -c "
        SELECT medical_rag.academic_pair_unblocked('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown'),
               medical_rag.academic_pair_unblocked('{\"academic_authorization\":{\"authorization_status\":\"USER_AUTHORIZED\",\"authorization_basis\":\"PROJECT_OWNER_DECLARATION\",\"usage_scope\":\"INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH\",\"academic_processing_allowed\":true}}'::jsonb, '{\"processing_restrictions\": null}'::jsonb, 'unknown', 'unknown'),
               pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown', '{}'::jsonb, true),
               pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'unknown', 'unknown', '{}'::jsonb, false);")
    [[ $post008 == $'f|t|t|f' ]] || { echo "Expected 007/008 post-upgrade closure, got: $post008" >&2; exit 1; }
    owner_auth='{"authorization_status":"USER_AUTHORIZED","authorization_basis":"PROJECT_OWNER_DECLARATION","usage_scope":"INTERNAL_NON_COMMERCIAL_ACADEMIC_RESEARCH","academic_processing_allowed":true}'
    post010=$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" -c "
        SELECT medical_rag.academic_pair_unblocked('{}'::jsonb, '{}'::jsonb, 'restricted', 'restricted', '$owner_auth'::jsonb, '{}'::jsonb),
               pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'restricted', 'restricted', jsonb_build_object('authorization', '$owner_auth'::jsonb), false),
               pharma.academic_evidence_allowed('{}'::jsonb, '{}'::jsonb, 'restricted', 'restricted', jsonb_build_object('authorization', '$owner_auth'::jsonb), true);")
    [[ $post010 == $'t|t|t' ]] || { echo "Expected 009/010 batch OWNER_DECLARATION + restricted parity, got: $post010" >&2; exit 1; }
    upgraded=$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" -c "
        SET ROLE pharma_research;
        SELECT string_agg(source_asset, ',' ORDER BY source_asset)
        FROM pharma.research_evidence WHERE dci_key = 'upgrade test ingredient';")
    [[ $upgraded == $'SET\nupgrade-fixture/reviewed_pdf,upgrade-fixture/xlsx' ]]
    echo "Migration 004 fixture reproduced format disparity. 005/006->007/008->009/010/011 upgrade closed unauthorized/null holes, established restricted+batch-auth parity, and preserved both approved assets."
fi
cluster_id=$(docker exec "$container" psql -XAt -U "$PGUSER" -d "$PGDATABASE" -c 'SELECT system_identifier FROM pg_control_system()')
export MEDQUERY_TEST_CLUSTER_ID="$cluster_id"
docker exec "$container" createdb -U "$PGUSER" -T "$PGDATABASE" medical_rag_v2_pharma_staging

consecutive_runs="${MEDQUERY_CONSECUTIVE_RUNS:-1}"
if ! [[ "$consecutive_runs" =~ ^[1-9][0-9]*$ ]]; then
    echo "MEDQUERY_CONSECUTIVE_RUNS must be a positive integer, got: $consecutive_runs" >&2
    exit 1
fi

export PYTHONPATH=".:tests${PYTHONPATH:+:$PYTHONPATH}"
for ((run_index = 1; run_index <= consecutive_runs; run_index++)); do
    if (( consecutive_runs > 1 )); then
        echo "=== Isolated test suite pass $run_index/$consecutive_runs ==="
    fi
    if (( $# == 0 )) || [[ "$1" == -* ]]; then
        "$python_bin" -m unittest discover -s tests -v "$@"
    else
        "$python_bin" -m unittest -v "$@"
    fi
done
