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

for migration in database/migrations/*.sql database/v2_migrations/*.sql; do
    docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U "$PGUSER" -d "$PGDATABASE" < "$migration" >/dev/null
done
cluster_id=$(docker exec "$container" psql -XAt -U "$PGUSER" -d "$PGDATABASE" -c 'SELECT system_identifier FROM pg_control_system()')
export MEDQUERY_TEST_CLUSTER_ID="$cluster_id"

"$python_bin" -m unittest discover -s tests -v "$@"
