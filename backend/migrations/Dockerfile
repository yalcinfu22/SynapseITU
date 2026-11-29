FROM python:3.13.6-slim-bookworm
WORKDIR /app/backend

RUN pip install --no-cache-dir alembic==1.18.4 sqlalchemy==2.0.48 asyncpg==0.31.0
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations

ENTRYPOINT ["alembic"]
