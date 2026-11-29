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
    --entrypoint python migrate -m app.university_import dummy-university "$@"
}

snapshot() {
  psql_db -d "$database" <<'SQL'
SELECT record_type, external_id, id, source_url
FROM university_records ORDER BY record_type, external_id;

SELECT f.external_id, l.relation, t.external_id
FROM university_record_links l
JOIN university_records f ON f.id = l.from_record_id
JOIN university_records t ON t.id = l.to_record_id
ORDER BY 1, 2;
SQL
}

first="$(run_import)"
echo "$first"
[[ "$first" == "catalogue: programs=2 labs=2 positions=2 stored=6 unchanged=0" ]]
before="$(snapshot)"
counts="$(psql_db -d "$database" -c "
  SELECT record_type, count(*), bool_and(
    source_url LIKE '%/' || record_type || 's/' || external_id
  )
  FROM university_records GROUP BY record_type ORDER BY record_type
")"
[[ "$counts" == $'lab|2|t\nposition|2|t\nprogram|2|t' ]]
links="$(psql_db -d "$database" -c "
  SELECT f.external_id, l.relation, t.external_id
  FROM university_record_links l
  JOIN university_records f ON f.id = l.from_record_id
  JOIN university_records t ON t.id = l.to_record_id
  ORDER BY 1, 2
")"
[[ "$links" == $'pos-vision-intern|position_lab|lab-vision\npos-wireless-ra|position_lab|lab-wireless\npos-wireless-ra|position_program|prog-cs-msc' ]]

second="$(run_import)"
echo "$second"
[[ "$second" == "catalogue: programs=2 labs=2 positions=2 stored=0 unchanged=6" ]]
[[ "$(snapshot)" == "$before" ]]
[[ "$(run_import prog-cs-msc)" == "prog-cs-msc: unchanged" ]]
echo "PASS: repeated import preserved all 6 records, their source URLs, and all 3 position links"
