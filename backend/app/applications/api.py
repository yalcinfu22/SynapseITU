"""HTTP routes of applications (WBS-6.1). Conventions: ADR-0004.

Each route lists only the errors it can return (Design Specification, Section 6.2). Every
route answers 503 ``not_configured`` while no storage is configured (Design Spec, Section 2,
R3); applying also answers 503 until student profiles (WBS-3.1) exist.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status

from app.applications.interest_service import InterestRequestService
from app.applications.schemas import (
    ApplicationList,
    ApplicationOut,
    InterestCreate,
    InterestDecision,
    InterestRequestList,
    InterestRequestOut,
    MemberList,
    StatusChange,
)
from app.applications.service import ApplicationService
from app.auth.current_user import CurrentUser, get_current_user, get_optional_user
from app.errors import ApiError, error_responses

router = APIRouter(tags=["applications"])


def get_application_service(request: Request) -> ApplicationService:
    service = request.app.state.application_service
    if service is None:
        raise ApiError(503, "not_configured", "Applications are not available yet.")
    return service


Service = Annotated[ApplicationService, Depends(get_application_service)]
User = Annotated[CurrentUser, Depends(get_current_user)]
Visitor = Annotated[CurrentUser | None, Depends(get_optional_user)]


@router.post(
    "/opportunities/{opportunity_id}/applications",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "The student had already applied: the existing application"},
        **error_responses(401, 403, 404, 409, 422, 503),
    },
)
async def apply(
    opportunity_id: UUID, user: User, service: Service, response: Response
) -> ApplicationOut:
    """Apply to an open opportunity (FR-30): 201 with the new application, or 200 with the
    existing one. 409 ``not_eligible`` lists each unmet or unchecked requirement."""
    view, created = await service.apply(user, opportunity_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return ApplicationOut.of(view)


@router.get("/applications/mine", responses=error_responses(401, 403, 503))
async def my_applications(user: User, service: Service) -> ApplicationList:
    """The student's applications with their status and history, newest first (FR-32)."""
    return ApplicationList(items=[ApplicationOut.of(v) for v in await service.mine(user)])


@router.get(
    "/opportunities/{opportunity_id}/applications",
    responses=error_responses(401, 403, 404, 422, 503),
)
async def applicants(opportunity_id: UUID, user: User, service: Service) -> ApplicationList:
    """The applications to one opportunity, for its owner (UI-06), newest first."""
    views = await service.applicants(user, opportunity_id)
    return ApplicationList(items=[ApplicationOut.of(v) for v in views])


@router.get("/opportunities/{opportunity_id}/members", responses=error_responses(404, 422, 503))
async def members(opportunity_id: UUID, user: Visitor, service: Service) -> MemberList:
    """How many accepted students work in the opportunity (FR-50). Its owner and its members
    also see their names; everyone else gets ``members: null``."""
    return MemberList.of(await service.members(user, opportunity_id))


@router.get("/applications/{application_id}", responses=error_responses(401, 403, 404, 422, 503))
async def get_application(application_id: UUID, user: User, service: Service) -> ApplicationOut:
    """One application with its history, for its student or the opportunity's owner."""
    return ApplicationOut.of(await service.get(user, application_id))


@router.post(
    "/applications/{application_id}/status",
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
async def change_status(
    application_id: UUID, data: StatusChange, user: User, service: Service
) -> ApplicationOut:
    """The owner decides (under_review, accepted, rejected); the student withdraws before a
    decision (FR-31). Accepting makes the student a member of the opportunity (FR-50)."""
    return ApplicationOut.of(await service.change_status(user, application_id, data.status))


# --- Interest requests (FR-33) ---


def get_interest_request_service(request: Request) -> InterestRequestService:
    service = request.app.state.interest_request_service
    if service is None:
        raise ApiError(503, "not_configured", "Interest requests are not available yet.")
    return service


InterestService = Annotated[InterestRequestService, Depends(get_interest_request_service)]


@router.post(
    "/opportunities/{opportunity_id}/interest-requests",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "The two already have a pending request: that request"},
        **error_responses(401, 403, 404, 409, 422, 503),
    },
)
async def send_interest_request(
    opportunity_id: UUID,
    data: InterestCreate,
    user: User,
    service: InterestService,
    response: Response,
) -> InterestRequestOut:
    """A student writes to the opportunity's owner; the owner writes to a student
    (``student_id``). 201 new, or 200 with the pending request of the two (FR-33)."""
    interest, created = await service.send(user, opportunity_id, data)
    other = await service.other_parties(user, [interest])
    if not created:
        response.status_code = status.HTTP_200_OK
    return InterestRequestOut.of(interest, other.get(interest.id))


@router.get("/interest-requests/mine", responses=error_responses(401, 403, 503))
async def my_interest_requests(user: User, service: InterestService) -> InterestRequestList:
    """Sent and received, newest first. Each carries the other person's name, and the
    e-mail address once the request is accepted."""
    requests = await service.mine(user)
    other = await service.other_parties(user, requests)
    return InterestRequestList(items=[InterestRequestOut.of(r, other.get(r.id)) for r in requests])


@router.get("/interest-requests/{request_id}", responses=error_responses(401, 403, 404, 422, 503))
async def get_interest_request(
    request_id: UUID, user: User, service: InterestService
) -> InterestRequestOut:
    """For its two people only."""
    interest = await service.get(user, request_id)
    other = await service.other_parties(user, [interest])
    return InterestRequestOut.of(interest, other.get(interest.id))


@router.post(
    "/interest-requests/{request_id}/decision",
    responses=error_responses(401, 403, 404, 409, 422, 503),
)
async def decide_interest_request(
    request_id: UUID, data: InterestDecision, user: User, service: InterestService
) -> InterestRequestOut:
    """The receiver accepts or declines; the sender withdraws; only while pending.
    Accepting shares both e-mail addresses between the two people."""
    interest = await service.decide(user, request_id, data.decision)
    other = await service.other_parties(user, [interest])
    return InterestRequestOut.of(interest, other.get(interest.id))
