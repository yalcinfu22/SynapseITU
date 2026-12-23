#!/usr/bin/env bash
# CI-only acceptance against a fresh, isolated Compose project. No local project
# volumes are touched, and no external page or LLM provider is contacted.
set -euo pipefail
project="synapseitu-uc18-${GITHUB_RUN_ID:-$$}"
export DB_PORT=15432 DUMMY_UNIVERSITY_PORT=18001
export POSTGRES_USER=synapseitu POSTGRES_PASSWORD=synapseitu-local POSTGRES_DB=synapseitu
export DUMMY_UNIVERSITY_SCENARIO=baseline UNIVERSITY_IMPORT_INTERVAL_SECONDS=86400
export UNIVERSITY_IMPORT_RETRY_DELAY_SECONDS=2
compose=(docker compose -p "$project" --profile university --profile university-agent)
cleanup() {
  "${compose[@]}" logs --tail=40 university-agent dummy-university || true
  "${compose[@]}" down -v --remove-orphans
}
trap cleanup EXIT

"${compose[@]}" config --quiet
"${compose[@]}" run --rm --build migrate upgrade head
"${compose[@]}" up -d --build --wait dummy-university
curl --fail --silent --show-error "http://127.0.0.1:$DUMMY_UNIVERSITY_PORT/health"
"${compose[@]}" run --rm --entrypoint python migrate -m app.university_import.demo_sources
"${compose[@]}" run --rm --entrypoint python migrate -m app.university_import.demo_sources
"${compose[@]}" run --rm --build --entrypoint python university-agent -m app.university_import.agent

scalar() {
  "${compose[@]}" exec -T db psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "$1"
}
test "$(scalar "SELECT count(*) FROM import_sources")" = 1
test "$(scalar "SELECT count(*) FROM university_records WHERE archived_at IS NULL")" = 6
test "$(scalar "SELECT count(*) FROM import_runs WHERE outcome='succeeded'")" = 1

"${compose[@]}" up -d --build university-agent
# The scheduled worker must actually complete its immediate first run.
for _ in $(seq 1 60); do
  if [[ "$(scalar "SELECT count(*) FROM import_runs WHERE outcome='succeeded'")" == 2 ]]; then
    break
  fi
  sleep 2
done
test "$(scalar "SELECT count(*) FROM import_runs WHERE outcome='succeeded'")" = 2
test "$(scalar "SELECT count(*) FROM university_records WHERE archived_at IS NULL")" = 6
test "$("${compose[@]}" exec -T university-agent printenv UNIVERSITY_IMPORT_RETRY_DELAY_SECONDS)" = 2

# The test helper creates its own migrated temporary database on this server.
output=$(docker run --rm --network host \
  -e SYNAPSEITU_TEST_POSTGRES=1 -e DB_PORT -e POSTGRES_USER -e POSTGRES_PASSWORD \
  synapseitu-backend:test uv run --locked --all-groups python -m pytest -q \
  -c pyproject.toml ../tests/backend/integration/test_university_scheduled_demo.py \
  ../tests/backend/integration/test_university_import_failure_notices.py 2>&1) || {
  printf '%s\n' "$output"
  exit 1
}
printf '%s\n' "$output"
grep -Eq '(^|[[:space:]])2 passed([[:space:],]|$)' <<<"$output"
