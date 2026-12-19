"""HTTP API of the eligibility search (WBS-7.1, UC-06; D-EP-0 to D-EP-2; ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.auth.current_user import CurrentUser, get_current_user
from app.eligibility.schemas import SearchItemOut, SearchOut
from app.eligibility.service import EligibilityService, ProfileNotFound
from app.errors import ApiError, error_responses

router = APIRouter(prefix="/eligibility", tags=["eligibility"])


async def require_student(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """A Student. get_current_user refuses a suspended account. Verification is not
    needed: a search only reads (FR-03)."""
    if user.role != "student":
        raise ApiError(403, "forbidden", "Only students can use this search.")
    return user


async def get_eligibility_service(
    request: Request,
    _: Annotated[CurrentUser, Depends(require_student)],
) -> EligibilityService:
    """The service of the application (``create_app``). Without a database it answers 503
    ``not_configured`` (R3). Login is checked first."""
    service = getattr(request.app.state, "eligibility_service", None)
    if service is None:
        raise ApiError(503, "not_configured", "The eligibility search is not available yet.")
    return service


@router.get(
    "/opportunities", response_model=SearchOut, responses=error_responses(401, 403, 404, 422, 503)
)
async def search_opportunities(
    student: Annotated[CurrentUser, Depends(require_student)],
    service: Annotated[EligibilityService, Depends(get_eligibility_service)],
    q: Annotated[str, Query(max_length=200)] = "",
    institution: str | None = None,
    eligible_only: bool = False,
) -> SearchOut:
    """Search the open opportunities and mark each one with its eligibility (FR-35, FR-36)."""
    try:
        result = await service.search(
            str(student.id),
            q,
            filters={"institution": institution} if institution else None,
            eligible_only=eligible_only,
        )
    except ProfileNotFound as err:
        raise ApiError(404, "profile_not_found", "Complete your profile to search.") from err
    return SearchOut(items=[SearchItemOut.of(e) for e in result.items], hint=result.hint)
