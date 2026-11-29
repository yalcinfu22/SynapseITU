FROM python:3.13.6-slim-bookworm
WORKDIR /app/backend

RUN pip install --no-cache-dir alembic==1.18.4 sqlalchemy==2.0.48 asyncpg==0.31.0 \
    httpx==0.28.1 pydantic==2.14.3
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/app/ai ./app/ai
COPY backend/app/university_import ./app/university_import

ENTRYPOINT ["alembic"]
