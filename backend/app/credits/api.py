"""Read the signed-in student's allowance and credit options (FR-38, FR-59)."""

from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, Request

from app.ai_search.api import require_verified_student
from app.auth.current_user import CurrentUser
from app.credits.allowance import CreditOptions
from app.errors import ERROR_RESPONSES, ApiError

router = APIRouter(prefix="/credits", tags=["credits"], responses=ERROR_RESPONSES)


class CreditOptionsReader(Protocol):
    async def options(self, student_id: str) -> CreditOptions: ...


async def get_credit_options_reader(request: Request) -> CreditOptionsReader:
    reader = request.app.state.credit_options_reader
    if reader is None:
        raise ApiError(503, "not_configured", "Credit options are not available yet.")
    return reader


@router.get("/ai-allowance")
async def get_ai_allowance(
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    reader: Annotated[CreditOptionsReader, Depends(get_credit_options_reader)],
) -> CreditOptions:
    return await reader.options(str(student.id))
