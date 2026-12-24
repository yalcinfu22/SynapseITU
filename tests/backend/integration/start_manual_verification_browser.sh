#!/usr/bin/env bash
# Disposable CI-only environment. Do not point this script at a shared DB.
set -euo pipefail
docker build -f backend/Dockerfile --target test -t uc01-backend:test .
docker pull axllent/mailpit:v1.33.1
docker run -d --name uc01-db -p 127.0.0.1:5432:5432 \
  -e POSTGRES_USER=synapseitu -e POSTGRES_PASSWORD=synapseitu-local \
  -e POSTGRES_DB=synapseitu pgvector/pgvector:0.8.7-pg17
for _ in $(seq 1 60); do
  if docker exec uc01-db pg_isready -h 127.0.0.1 -U synapseitu -d synapseitu; then break; fi
  sleep 1
done
docker exec uc01-db pg_isready -h 127.0.0.1 -U synapseitu -d synapseitu
export DATABASE_URL=postgresql://synapseitu:synapseitu-local@127.0.0.1:5432/synapseitu
docker run --rm --network host -e DATABASE_URL uc01-backend:test \
  uv run --locked --all-groups alembic upgrade head
hash=$(docker run --rm uc01-backend:test /app/backend/.venv/bin/python \
  -c 'from app.auth.passwords import hash_password; print(hash_password("synthetic-browser-password-42"))')
docker exec -i uc01-db psql -X -v ON_ERROR_STOP=1 -v hash="$hash" -U synapseitu -d synapseitu <<'SQL'
INSERT INTO institutions(id,name) VALUES ('00000000-0000-0000-0000-000000000001','UC01 synthetic institution');
INSERT INTO institution_domains(domain,institution_id) VALUES ('uc01.example.edu','00000000-0000-0000-0000-000000000001');
INSERT INTO users(id,email,name,password_hash,role,verified_at)
VALUES ('00000000-0000-0000-0000-000000000002','admin@uc01.example.edu','Synthetic administrator',:'hash','admin',now());
SQL
# SMTP is intentionally unavailable at startup; the browser test starts Mailpit
# only after the manual decisions have completed.
docker run -d --name uc01-backend --network host -e DATABASE_URL \
  -e AUTH_SIGNING_KEY=uc01-synthetic-ci-not-a-production-secret-123456 \
  -e AUTH_ISSUER=synapseitu -e AUTH_AUDIENCE=synapseitu-api \
  -e AUTH_BROWSER_ORIGIN=http://localhost:3000 -e AUTH_LOCAL_DEVELOPMENT=true \
  -e SMTP_HOST=127.0.0.1 -e SMTP_PORT=1025 -e SMTP_SECURITY=mailpit \
  uc01-backend:test uv run --locked --all-groups uvicorn app.main:app \
  --host 127.0.0.1 --port 8000 --no-access-log
for _ in $(seq 1 60); do
  if curl -fsS http://localhost:8000/health; then break; fi
  sleep 1
done
curl -fsS http://localhost:8000/health
