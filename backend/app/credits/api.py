"""Read the signed-in student's allowance and credit options (FR-38, FR-59)."""

from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, Request

from app.auth.current_user import CurrentUser, get_current_user
from app.credits.allowance import CreditOptions
from app.errors import ApiError, error_responses

router = APIRouter(prefix="/credits", tags=["credits"])


async def require_verified_student(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    if user.role != "student" or user.suspended:
        raise ApiError(403, "forbidden", "Only active students can view AI credit options.")
    if not user.verified:
        raise ApiError(403, "not_verified", "Verify your e-mail address to view AI credit options.")
    return user


class CreditOptionsReader(Protocol):
    async def options(self, student_id: str) -> CreditOptions: ...


async def get_credit_options_reader(request: Request) -> CreditOptionsReader:
    reader = request.app.state.credit_options_reader
    if reader is None:
        raise ApiError(503, "not_configured", "Credit options are not available yet.")
    return reader


@router.get("/ai-allowance", responses=error_responses(401, 403, 503))
async def get_ai_allowance(
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    reader: Annotated[CreditOptionsReader, Depends(get_credit_options_reader)],
) -> CreditOptions:
    return await reader.options(str(student.id))
