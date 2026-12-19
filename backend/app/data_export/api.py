"""HTTP route of the data export (#140, first phase; ADR-0004).

``POST /data-exports`` checks the password again and answers with the zip at once, as base64
in JSON: the browser's authenticated request helper reads JSON answers only. The page saves
the file. The answer is never cached.
"""

import base64
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, SecretStr

from app.auth.current_user import CurrentUser, get_current_user
from app.data_export.service import DataExportService
from app.errors import ApiError, error_responses

router = APIRouter(prefix="/data-exports", tags=["data-export"])


class ExportIn(BaseModel):
    password: SecretStr


class ExportOut(BaseModel):
    filename: str
    content_type: str = "application/zip"
    content_base64: str


def get_data_export_service(request: Request) -> DataExportService:
    service = request.app.state.data_export_service
    if service is None:
        raise ApiError(503, "not_configured", "The data export is not available yet.")
    return service


@router.post("", responses=error_responses(401, 403, 422, 429, 503))
async def export_my_data(
    body: ExportIn,
    response: Response,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[DataExportService, Depends(get_data_export_service)],
) -> ExportOut:
    """Every logged-in role exports its own data. A wrong password is 422 ``invalid_password``;
    a second export within a minute is 429 ``export_rate_limited``; files over the size limit
    are 503 ``export_too_large``."""
    archive = await service.export(user, body.password.get_secret_value())
    response.headers["Cache-Control"] = "no-store"
    return ExportOut(
        filename=archive.filename,
        content_base64=base64.b64encode(archive.content).decode("ascii"),
    )
