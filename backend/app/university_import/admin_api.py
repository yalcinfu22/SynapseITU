"""Admin dashboard reads for university import runs (FR-69)."""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

from app.auth.current_user import CurrentUser, get_current_user
from app.errors import ApiError, error_responses

RunStatus = Literal["running", "succeeded", "partial", "failed"]
logger = logging.getLogger(__name__)

RUN_SUMMARIES = """
SELECT run.id, run.started_at, run.finished_at, run.outcome,
       counts.succeeded_sources, counts.failed_sources
FROM import_runs AS run
CROSS JOIN LATERAL (
    SELECT count(*) FILTER (WHERE status = 'succeeded') AS succeeded_sources,
           count(*) FILTER (WHERE status = 'failed') AS failed_sources
    FROM import_source_runs
    WHERE run_id = run.id
) AS counts
"""

RUN_SOURCES = """
SELECT source.source_key, source.base_url AS source_url, source.last_success_at,
       result.status, result.attempts,
       result.records_seen, result.records_changed, result.records_archived,
       result.error_reason, result.started_at, result.finished_at
FROM import_source_runs AS result
JOIN import_sources AS source ON source.id = result.source_id
WHERE result.run_id = $1
ORDER BY source.source_key
"""


class ImportStatusConnection(Protocol):
    async def fetch(self, query: str, *args): ...

    async def fetchrow(self, query: str, *args): ...


class ImportRunSummary(BaseModel):
    id: UUID
    started_at: datetime
    finished_at: datetime | None
    outcome: RunStatus
    succeeded_sources: int
    failed_sources: int


class ImportSourceResult(BaseModel):
    source_key: str
    source_url: str
    last_success_at: datetime | None
    status: RunStatus
    attempts: int
    records_seen: int
    records_changed: int
    records_archived: int
    error_reason: str | None
    started_at: datetime
    finished_at: datetime | None


class ImportRunDetail(ImportRunSummary):
    sources: list[ImportSourceResult]


async def _read_report[T](query: Awaitable[T]) -> T:
    try:
        return await query
    except Exception as error:
        logger.error("Could not read university import report (%s)", type(error).__name__)
        raise ApiError(
            503, "import_status_unavailable", "Import status is temporarily unavailable."
        ) from error


def create_admin_import_router(get_connection: Callable) -> APIRouter:
    """Mount with the app's request-scoped database dependency."""

    async def require_admin(
        user: Annotated[CurrentUser, Depends(get_current_user)], response: Response
    ) -> None:
        if user.role != "admin":
            raise ApiError(403, "forbidden", "Administrator access is required.")
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(
        prefix="/admin/university-import/runs",
        tags=["admin university import"],
        dependencies=[Depends(require_admin)],
    )

    @router.get("", responses=error_responses(401, 403, 422, 503))
    async def recent_runs(
        connection: Annotated[ImportStatusConnection, Depends(get_connection)],
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> list[ImportRunSummary]:
        rows = await _read_report(
            connection.fetch(
                RUN_SUMMARIES + "ORDER BY run.started_at DESC, run.id DESC LIMIT $1", limit
            )
        )
        return [ImportRunSummary.model_validate(dict(row)) for row in rows]

    @router.get("/{run_id}", responses=error_responses(401, 403, 404, 422, 503))
    async def run_detail(
        run_id: UUID,
        connection: Annotated[ImportStatusConnection, Depends(get_connection)],
    ) -> ImportRunDetail:
        summary = await _read_report(
            connection.fetchrow(RUN_SUMMARIES + "WHERE run.id = $1", run_id)
        )
        if summary is None:
            raise ApiError(404, "not_found", "Import run not found.")
        sources = await _read_report(connection.fetch(RUN_SOURCES, run_id))
        return ImportRunDetail.model_validate(
            dict(summary) | {"sources": [dict(s) for s in sources]}
        )

    return router
