"""HTTP routes of the data export (#140; background job of #253; ADR-0004).

``POST /data-exports`` checks the password again and starts a job: 202 with the job, which
the account page shows as "in preparation". ``GET /data-exports/latest`` is the state of the
user's last export. ``GET /data-exports/{id}/file`` gives the finished zip to its own user
only, as base64 in JSON: the browser's authenticated request helper reads JSON answers only.
Neither answer is cached.
"""

import base64
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, SecretStr

from app.auth.current_user import CurrentUser, get_current_user
from app.data_export.jobs import EXPORT_INTERVAL, ExportJob
from app.data_export.service import DataExportService
from app.errors import ApiError, error_responses

router = APIRouter(prefix="/data-exports", tags=["data-export"])


class ExportIn(BaseModel):
    password: SecretStr


class ExportJobOut(BaseModel):
    id: UUID
    state: Literal["preparing", "ready", "failed", "expired"]
    created_at: datetime
    finished_at: datetime | None
    # Until when the file can be downloaded (a ready export).
    expires_at: datetime | None
    # When the user can start the next export; a failed export does not wait.
    next_export_at: datetime | None

    @classmethod
    def of(cls, job: ExportJob) -> "ExportJobOut":
        waits = job.state != "failed"
        return cls(
            id=job.id,
            state=job.state,
            created_at=job.created_at,
            finished_at=job.finished_at,
            expires_at=job.expires_at if job.state == "ready" else None,
            next_export_at=job.created_at + EXPORT_INTERVAL if waits else None,
        )


class ExportOut(BaseModel):
    filename: str
    content_type: str = "application/zip"
    content_base64: str


def get_data_export_service(request: Request) -> DataExportService:
    service = request.app.state.data_export_service
    if service is None:
        raise ApiError(503, "not_configured", "The data export is not available yet.")
    return service


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 422, 429, 503),
)
async def start_my_data_export(
    body: ExportIn,
    response: Response,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[DataExportService, Depends(get_data_export_service)],
) -> ExportJobOut:
    """Every logged-in role exports its own data. A wrong password is 422 ``invalid_password``;
    a second export within 24 hours is 429 ``export_rate_limited`` (a failed one does not
    count). The user is notified when the zip is ready."""
    job = await service.start(user, body.password.get_secret_value())
    response.headers["Cache-Control"] = "no-store"
    return ExportJobOut.of(job)


@router.get("/latest", responses=error_responses(401, 403, 503))
async def my_latest_data_export(
    response: Response,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[DataExportService, Depends(get_data_export_service)],
) -> ExportJobOut | None:
    """The user's last export, or null when there is none."""
    job = await service.latest(user)
    response.headers["Cache-Control"] = "no-store"
    return None if job is None else ExportJobOut.of(job)


@router.get("/{job_id}/file", responses=error_responses(401, 403, 404, 409, 410, 503))
async def download_my_data_export(
    job_id: UUID,
    response: Response,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[DataExportService, Depends(get_data_export_service)],
) -> ExportOut:
    """Only the user of the export. Another user's export, like an unknown one, is 404;
    410 ``export_expired`` 24 hours after it was ready."""
    archive = await service.download(user, job_id)
    response.headers["Cache-Control"] = "no-store"
    return ExportOut(
        filename=archive.filename,
        content_base64=base64.b64encode(archive.content).decode("ascii"),
    )
