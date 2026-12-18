#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."
source_url="${1:-http://dummy-university:8000}"
database="synapseitu_import_test_$(python -c 'from uuid import uuid4; print(uuid4().hex)')"

psql_db() {
  docker compose exec -T db sh -c 'exec psql -XqAt -U "$POSTGRES_USER" "$@"' \
    psql -v ON_ERROR_STOP=1 "$@"
}

psql_db -d postgres -c "CREATE DATABASE $database TEMPLATE template0"
trap 'psql_db -d postgres -c "DROP DATABASE $database WITH (FORCE)"' EXIT

if [[ "${SYNAPSEITU_CATALOGUE_ALEMBIC:-0}" == 1 ]]; then
  run_migration() {
    docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" migrate "$@"
  }
  run_migration upgrade 007
  run_migration downgrade 006
  run_migration upgrade 007
else
  # Exercise the feature alone while the preceding revisions are in review.
  psql_db -d "$database" --single-transaction -f - < backend/migrations/001_baseline.up.sql
  psql_db -d "$database" --single-transaction -f - \
    < backend/migrations/007_university_catalogue.up.sql
fi

if [[ "$source_url" == "--public-page-only" ]]; then
  psql_db -d "$database" <<'SQL'
INSERT INTO institutions (id, name)
VALUES ('00000000-0000-0000-0000-000000000001', 'MIT');

INSERT INTO import_sources (id, institution_id, source_key, source_type, base_url)
VALUES ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000001',
        'mit-eecs-phd', 'public_page',
        'https://catalog.mit.edu/schools/engineering/electrical-engineering-computer-science/');
SQL

  docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" \
    --entrypoint python university-agent -m app.university_import.agent

  public_result="$(psql_db -d "$database" <<'SQL'
SELECT count(*), coalesce(bool_and(
    record_type = 'program' AND external_id = 'mit-eecs-phd'
    AND record.source_url = source.base_url AND archived_at IS NULL
    AND length(trim(description)) >= 20 AND record.payload->>'degree_level' = 'PhD'
    AND source.last_success_at IS NOT NULL AND source_run.status = 'succeeded'
    AND source_run.records_seen = 1 AND source_run.records_changed = 1
    AND run.outcome = 'succeeded'
), false)
FROM university_records AS record
JOIN import_sources AS source ON source.id = record.source_id
JOIN import_source_runs AS source_run ON source_run.source_id = source.id
JOIN import_runs AS run ON run.id = source_run.run_id;
SQL
)"
  if [[ "$public_result" != '1|t' ]]; then
    printf 'FAIL: expected one valid MIT record and a successful run, got %s\n' "$public_result" >&2
    exit 1
  fi
  echo "PASS: live MIT extraction stored one PhD programme with its source URL"
  exit 0
fi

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

run_agent() {
  docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" \
    --entrypoint python migrate -m app.university_import.agent
}

# Simulate an outdated local record and a record no longer present upstream.
psql_db -d "$database" <<'SQL'
UPDATE university_records SET description = 'Old description', payload_hash = 'stale'
WHERE external_id = 'prog-cs-msc';

INSERT INTO university_records (id, source_id, record_type, external_id, name, description,
                                source_url, payload_hash, payload)
VALUES ('00000000-0000-0000-0000-000000000003', '00000000-0000-0000-0000-000000000002',
        'program', 'retired-program', 'Retired', '', 'http://dummy.test/retired', 'retired', '{}');
SQL

check_search() {
  docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" \
    --entrypoint python migrate - "$1" <<'PYTHON'
import asyncio
import sys

from app.university_import.chatbot_store import PostgresUniversityRecords
from app.university_import.postgres import connect_database, search_active_records


async def main():
    connection = await connect_database()
    try:
        old = await search_active_records(connection, "old description")
        retired = await search_active_records(connection, "retired")
        updated = await search_active_records(connection, "graduate study computing")
        if sys.argv[1] == "before":
            assert len(old) == len(retired) == 1 and not updated
        else:
            assert not old and not retired and len(updated) == 1
            assert updated[0]["institution"] == "Demo University"
            assert updated[0]["record_type"] == "program"
            assert updated[0]["source_url"].endswith("/programs/prog-cs-msc")

            catalogue = PostgresUniversityRecords(connection, dict, dict)
            assert len(await catalogue.active()) == 6
            assert await catalogue.get("00000000-0000-0000-0000-000000000003") is None
            program = await catalogue.get(str(updated[0]["id"]))
            assert program["details"]["degree_level"] == "MSc"
            positions = await catalogue.active("position")
            position = next(p for p in positions if p["source_url"].endswith("/pos-wireless-ra"))
            links = await catalogue.links(position["id"])
            assert [(link["relation"], link["record"]["kind"]) for link in links] == [
                ("position_lab", "lab"),
                ("position_program", "program"),
            ]
    finally:
        await connection.close()


asyncio.run(main())
PYTHON
}

check_search before
run_agent
run_agent
check_search after
echo "PASS: catalogue search picked up changed text and hid the archived record"
echo "PASS: chatbot catalogue reads returned active records, source URLs, and position links"
agent_results="$(psql_db -d "$database" <<'SQL'
SELECT outcome, status, attempts, records_seen, records_changed, records_archived,
       last_success_at IS NOT NULL
FROM import_runs JOIN import_source_runs ON run_id = import_runs.id
JOIN import_sources ON source_id = import_sources.id
ORDER BY import_runs.started_at;

SELECT count(*) FILTER (WHERE archived_at IS NULL),
       count(*) FILTER (WHERE archived_at IS NOT NULL),
       bool_or(external_id = 'prog-cs-msc' AND description <> 'Old description')
FROM university_records;
SQL
)"
[[ "$agent_results" == $'succeeded|succeeded|1|6|1|1|t\nsucceeded|succeeded|1|6|0|0|t\n6|1|t' ]]
echo "PASS: agent updated one record, archived one missing record, and logged two runs"

# Return a partial snapshot followed by HTTP 503 without restarting the shared API.
docker compose run --rm -T --no-deps -e "POSTGRES_DB=$database" \
  --entrypoint python migrate - <<'PYTHON'
import asyncio
from functools import partial
from unittest.mock import patch

import httpx

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.university_import import agent
from app.university_import.postgres import connect_database


async def main():
    requests = []

    def respond(request):
        path = request.url.path
        requests.append(path)
        return httpx.Response(503 if path == "/positions" else 200, json=[])

    client_factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(respond))
    connection = await connect_database()
    try:
        async def snapshot():
            return (
                await connection.fetch("SELECT * FROM university_records ORDER BY id"),
                await connection.fetch(
                    "SELECT * FROM university_record_links ORDER BY from_record_id, relation"
                ),
                await connection.fetchval("SELECT last_success_at FROM import_sources"),
            )

        before = await snapshot()
        async with client_factory() as client:
            gateway = LLMGateway(FakeLLM([]))

            async def importer(conn, source):
                return await agent.import_source(conn, source, client, gateway)

            async def no_backoff(_):
                pass

            with patch.object(agent.httpx, "AsyncClient", client_factory):
                assert await agent.run_all(connection, importer, sleep=no_backoff) == "failed"

        assert await snapshot() == before
        assert requests == ["/programs", "/labs", "/positions"] * 4
        latest = await connection.fetchrow("""
            SELECT outcome, status, attempts, records_changed, records_archived, error_reason
            FROM import_runs JOIN import_source_runs ON import_runs.id = run_id
            ORDER BY import_runs.started_at DESC
            LIMIT 1
        """)
        assert tuple(latest) == ("failed", "failed", 4, 0, 0, "HTTP 503")
    finally:
        await connection.close()


asyncio.run(main())
PYTHON
echo "PASS: HTTP 503 left catalogue records, links and last successful sync unchanged"
