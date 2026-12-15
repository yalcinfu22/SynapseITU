"""HTTP API of "Most fitting for me" (WBS-8.2, UC-07; D-EP-1, D-EP-4, EP-3; ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.ai_search.schemas import RunIn, RunOut
from app.ai_search.service import AISearchService
from app.auth.current_user import CurrentUser
from app.eligibility.api import require_student
from app.eligibility.service import ProfileNotFound
from app.errors import ApiError, error_responses

router = APIRouter(prefix="/ai-search", tags=["ai-search"])


async def require_verified_student(
    user: Annotated[CurrentUser, Depends(require_student)],
) -> CurrentUser:
    """An active and verified Student (FR-38)."""
    if not user.verified:
        raise ApiError(403, "not_verified", "Verify your e-mail address to use the AI search.")
    return user


async def get_ai_search_service(
    _: Annotated[CurrentUser, Depends(require_verified_student)],
) -> AISearchService:
    """Replaced when the CV summaries (4.2), the switches (2.2) and the allowance (11.1) exist."""
    raise ApiError(503, "not_configured", "The AI search is not available yet.")


@router.post(
    "/runs",
    response_model=RunOut,
    status_code=200,
    responses=error_responses(401, 403, 404, 422, 503),
)
async def run_ai_search(
    body: RunIn,
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    service: Annotated[AISearchService, Depends(get_ai_search_service)],
) -> RunOut:
    """Run "Most fitting for me" once (FR-38, FR-39).

    Every outcome is a 200: switch off, no CV summary, limit reached and an empty pool are
    the alternative flows of UC-07, not errors.
    """
    try:
        result = await service.run(str(student.id), str(body.key))
    except ProfileNotFound as err:
        # The service has already released the reservation.
        raise ApiError(404, "profile_not_found", "Complete your profile first.") from err
    return RunOut.of(result)
