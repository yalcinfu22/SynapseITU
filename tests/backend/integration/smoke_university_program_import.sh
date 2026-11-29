#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."
source_url="${1:-http://host.docker.internal:8001}"
database="synapseitu_import_test_$(python -c 'from uuid import uuid4; print(uuid4().hex)')"

psql_db() {
  docker compose exec -T db sh -c 'exec psql -XqAt -U "$POSTGRES_USER" "$@"' \
    psql -v ON_ERROR_STOP=1 "$@"
}

psql_db -d postgres -c "CREATE DATABASE $database TEMPLATE template0"
trap 'psql_db -d postgres -c "DROP DATABASE $database WITH (FORCE)"' EXIT

docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" migrate upgrade 001
psql_db -d "$database" --single-transaction -f - \
  < backend/migrations/003_university_catalogue.up.sql

psql_db -d "$database" -v "source_url=$source_url" <<'SQL'
INSERT INTO institutions (id, name)
VALUES ('00000000-0000-0000-0000-000000000001', 'Demo University');

INSERT INTO import_sources (id, institution_id, source_key, source_type, base_url, external_university_id)
VALUES ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000001',
        'dummy-university', 'dummy_api', :'source_url', 'demo-uni');
SQL

run_import() {
  docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" \
    --entrypoint python migrate -m app.university_import dummy-university prog-cs-msc
}

[[ "$(run_import)" == "prog-cs-msc: stored" ]]
[[ "$(run_import)" == "prog-cs-msc: unchanged" ]]
row="$(psql_db -d "$database" -c "
  SELECT count(*), coalesce(bool_and(source_url LIKE '%/programs/prog-cs-msc'), false)
  FROM university_records WHERE record_type = 'program' AND external_id = 'prog-cs-msc'
")"
[[ "$row" == "1|t" ]]
echo "PASS: imported prog-cs-msc twice, retained one row and its source URL"
