#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."
suffix="$(date +%s)-$$"
network="synapseitu-allowance-test-$suffix"
database="$network-db"
image="synapseitu-backend:allowance-test"

docker build -f backend/Dockerfile --target test -t "$image" .
docker network create "$network" >/dev/null
cleanup() {
  docker rm -f "$database" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker run --rm -d --name "$database" --network "$network" --network-alias db \
  -e POSTGRES_USER=allowance_test -e POSTGRES_PASSWORD=allowance_test \
  -e POSTGRES_DB=allowance_test pgvector/pgvector:0.8.7-pg17 >/dev/null
deadline=$((SECONDS + 45))
until docker exec "$database" pg_isready -h 127.0.0.1 -U allowance_test -d allowance_test >/dev/null; do
  if ((SECONDS >= deadline)); then
    docker logs "$database" >&2
    exit 1
  fi
  sleep 1
done

docker run --rm --network "$network" \
  -e SYNAPSEITU_ALLOWANCE_TEST_DATABASE_URL=postgresql://allowance_test:allowance_test@db:5432/allowance_test \
  "$image" sh -ec '
    uv pip install --python .venv/bin/python asyncpg==0.31.0
    .venv/bin/python -m pytest -c pyproject.toml -q ../tests/backend/integration/test_postgres_allowance.py
  '
