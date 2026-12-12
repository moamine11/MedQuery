#!/usr/bin/env bash
# From the repository root. Pass a dedicated, empty pgvector container and portable package.
set -euo pipefail
container=${1:?dedicated container required}
dir=${2:?verified package directory required}
run=(docker exec -i -u postgres "$container" psql -Xq -v ON_ERROR_STOP=1 -d medical_rag_v2_pharma_staging)
[[ $( "${run[@]}" -Atc "select count(*) from pg_namespace where nspname in ('medical_rag','corpus','pharma')" ) == 0 ]]
for migration in $(printf '%s\n' database/{migrations,v2_migrations}/*.sql | sort -t/ -k3,3); do
  "${run[@]}" < "$migration"
done
{
 echo BEGIN\;
 cat database/release.sql
 for table in assets sheets observations pages chunks; do
    if [[ $table == chunks ]]; then
      echo 'CREATE TEMP TABLE incoming(payload jsonb) ON COMMIT DROP;'
      dest=incoming
    else dest=$table; fi
    echo "COPY $dest(payload) FROM STDIN WITH (FORMAT csv, DELIMITER E'\\x01', QUOTE E'\\x02');"
    cat "$dir/core/$table.jsonl"
    if [[ -f "$dir/temporary/$table.jsonl" ]]; then cat "$dir/temporary/$table.jsonl"; fi
    echo '\.'
    if [[ $table == chunks ]]; then
      echo "INSERT INTO chunks(payload,embedding) SELECT payload-'vector',(payload->>'vector')::vector FROM incoming;"
    fi
    if [[ $table == assets ]]; then
      echo 'SELECT 1 / ((count(*)=503)::int) FROM eligible;'
    fi
 done
 cat database/check_release.sql
 echo 'COMMIT;'
} | "${run[@]}"
