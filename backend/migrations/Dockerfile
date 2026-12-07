FROM python:3.13.6-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app/backend

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --group migrations --no-install-project
ENV PATH="/app/backend/.venv/bin:$PATH"
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/app/ai ./app/ai
COPY backend/app/university_import ./app/university_import

ENTRYPOINT ["/app/backend/.venv/bin/alembic"]
