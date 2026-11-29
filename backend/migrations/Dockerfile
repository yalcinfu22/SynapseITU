FROM python:3.13.6-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app/backend

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --only-group migrations --no-install-project
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations

ENTRYPOINT ["/app/backend/.venv/bin/alembic"]
