"""HTTP API of the eligibility search (WBS-7.1, UC-06; D-EP-0 to D-EP-2; ADR-0004)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request

from app.auth.current_user import CurrentUser, get_current_user
from app.eligibility.schemas import HiddenItemOut, HiddenListOut, SearchItemOut, SearchOut
from app.eligibility.service import (
    EligibilityService,
    MarksNotConfigured,
    OpportunityNotFound,
    ProfileNotFound,
)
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


async def require_verified_student(
    user: Annotated[CurrentUser, Depends(require_student)],
) -> CurrentUser:
    """A verified Student. An unverified student has read-only access (FR-03)."""
    if not user.verified:
        raise ApiError(403, "not_verified", "Verify your e-mail address to hide opportunities.")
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
    work_time: Literal["full_time", "part_time", "flexible"] | None = None,
    location_type: Literal["on_site", "remote", "hybrid"] | None = None,
    city: Annotated[str | None, Query(max_length=80)] = None,
    tag: Annotated[str | None, Query(max_length=40)] = None,
    institution_kind: Literal[
        "university",
        "hospital",
        "private_company",
        "state_institution",
        "research_center",
        "ngo",
        "other",
    ]
    | None = None,
    eligible_only: bool = False,
    include_hidden: Annotated[
        bool,
        Query(
            description='Also list the opportunities that the student marked as "not interested".'
        ),
    ] = False,
) -> SearchOut:
    """Search the open opportunities and mark each one with its eligibility (FR-35, FR-36)."""
    try:
        result = await service.search(
            str(student.id),
            q,
            filters={
                name: value
                for name, value in {
                    "institution": institution,
                    "work_time": work_time,
                    "location_type": location_type,
                    "city": city,
                    "tag": tag,
                    "institution_kind": institution_kind,
                }.items()
                if value
            }
            or None,
            eligible_only=eligible_only,
            include_hidden=include_hidden,
        )
    except ProfileNotFound as err:
        raise ApiError(404, "profile_not_found", "Complete your profile to search.") from err
    return SearchOut(
        items=[SearchItemOut.of(e, e.opportunity.id in result.hidden_ids) for e in result.items],
        hint=result.hint,
        work_time_preference=result.work_time,
    )


# --- Hidden opportunities (issue #139) -------------------------------------------------------
# No route here starts an AI run, reads the AI allowance or calls a provider. Hide and show
# are actions under the resource (ADR-0004, section 1): POST, idempotent, 204.

NOT_CONFIGURED = ApiError(503, "not_configured", "Hiding opportunities is not available yet.")

OpportunityId = Annotated[
    str,
    Path(min_length=1, max_length=64, description="The id of a published opportunity."),
]


@router.get(
    "/hidden-opportunities",
    response_model=HiddenListOut,
    responses=error_responses(401, 403, 503),
)
async def list_hidden_opportunities(
    student: Annotated[CurrentUser, Depends(require_student)],
    service: Annotated[EligibilityService, Depends(get_eligibility_service)],
) -> HiddenListOut:
    """The opportunities that the student marked as "not interested", newest first.

    A closed opportunity stays in the list. Error codes: 401 `not_authenticated`; 403
    `forbidden` (the user is not a student) or `account_suspended`; 503 `not_configured`.
    """
    items = await service.hidden_list(str(student.id))
    return HiddenListOut(items=[HiddenItemOut.of(i) for i in items])


@router.post(
    "/opportunities/{opportunity_id}/hide",
    status_code=204,
    responses=error_responses(401, 403, 404, 422, 503),
)
async def hide_opportunity(
    opportunity_id: OpportunityId,
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    service: Annotated[EligibilityService, Depends(get_eligibility_service)],
) -> None:
    """Mark an opportunity as "not interested". A second call changes nothing.

    Error codes: 401 `not_authenticated`; 403 `forbidden` (the user is not a student),
    `not_verified` or `account_suspended`; 404 `opportunity_not_found` (no published
    opportunity has this id); 422 `validation_failed`; 503 `not_configured`.
    """
    try:
        await service.hide(str(student.id), opportunity_id)
    except MarksNotConfigured as err:
        raise NOT_CONFIGURED from err
    except OpportunityNotFound as err:
        raise ApiError(404, "opportunity_not_found", "This opportunity does not exist.") from err


@router.post(
    "/opportunities/{opportunity_id}/show",
    status_code=204,
    responses=error_responses(401, 403, 422, 503),
)
async def show_opportunity(
    opportunity_id: OpportunityId,
    student: Annotated[CurrentUser, Depends(require_verified_student)],
    service: Annotated[EligibilityService, Depends(get_eligibility_service)],
) -> None:
    """Remove the mark. No error when there is no mark.

    Error codes: 401 `not_authenticated`; 403 `forbidden` (the user is not a student),
    `not_verified` or `account_suspended`; 422 `validation_failed`; 503 `not_configured`.
    """
    try:
        await service.show(str(student.id), opportunity_id)
    except MarksNotConfigured as err:
        raise NOT_CONFIGURED from err
