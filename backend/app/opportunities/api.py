"""HTTP routes of opportunity management (WBS-5.1). Conventions: ADR-0004.

Each route lists only the errors it can return (Design Specification, Section 6.2).
A 422 on a route with ``{opportunity_id}`` also covers an ID that is not a UUID. Every route
answers 503 ``not_configured`` while no storage is configured (Design Spec, Section 2, R3).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.auth.current_user import CurrentUser, get_current_user, get_optional_user
from app.errors import ApiError, error_responses
from app.opportunities.schemas import (
    InstitutionList,
    InstitutionOut,
    InstitutionUpdate,
    OpportunityCreate,
    OpportunityList,
    OpportunityOut,
    OpportunityUpdate,
)
from app.opportunities.service import OpportunityService

router = APIRouter(prefix="/opportunities", tags=["opportunities"])
institutions_router = APIRouter(prefix="/institutions", tags=["opportunities"])

# The owner changes one of their opportunities: not logged in, not allowed (not the owner,
# suspended), unknown or hidden, wrong status, invalid field or ID, no storage configured.
CHANGE_ERRORS = error_responses(401, 403, 404, 409, 422, 503)


def get_opportunity_service(request: Request) -> OpportunityService:
    service = request.app.state.opportunity_service
    if service is None:
        raise ApiError(503, "not_configured", "Opportunities are not available yet.")
    return service


Service = Annotated[OpportunityService, Depends(get_opportunity_service)]
User = Annotated[CurrentUser, Depends(get_current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(get_optional_user)]


@router.post("", status_code=status.HTTP_201_CREATED, responses=error_responses(401, 403, 422, 503))
async def create_opportunity(
    data: OpportunityCreate, user: User, service: Service
) -> OpportunityOut:
    """Create an opportunity as a draft, or publish it as open (FR-25)."""
    return OpportunityOut.of(await service.create(user, data))


@router.get("/mine", responses=error_responses(401, 403, 503))
async def list_my_opportunities(user: User, service: Service) -> OpportunityList:
    """The current owner's opportunities, drafts included, newest first."""
    return OpportunityList(items=[OpportunityOut.of(o) for o in await service.list_mine(user)])


@router.get("/{opportunity_id}", responses=error_responses(404, 422, 503))
async def get_opportunity(
    opportunity_id: UUID, user: OptionalUser, service: Service
) -> OpportunityOut:
    """Anyone can read a published opportunity; only the owner can read a draft."""
    return OpportunityOut.of(await service.get(user, opportunity_id))


@router.patch("/{opportunity_id}", responses=CHANGE_ERRORS)
async def update_opportunity(
    opportunity_id: UUID, data: OpportunityUpdate, user: User, service: Service
) -> OpportunityOut:
    """Change the fields that are sent (FR-26). ``requirements`` replaces the whole list."""
    return OpportunityOut.of(await service.update(user, opportunity_id, data))


@router.post("/{opportunity_id}/publish", responses=CHANGE_ERRORS)
async def publish_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Draft to open. Creates the opportunity's board through WBS-9.1 (FR-27)."""
    return OpportunityOut.of(await service.publish(user, opportunity_id))


@router.post("/{opportunity_id}/close", responses=CHANGE_ERRORS)
async def close_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Open to closed: no new applications; still visible to discovery (FR-26)."""
    return OpportunityOut.of(await service.close(user, opportunity_id))


@router.post("/{opportunity_id}/reopen", responses=CHANGE_ERRORS)
async def reopen_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Closed to open again. The deadline must be in the future."""
    return OpportunityOut.of(await service.reopen(user, opportunity_id))


@router.post("/{opportunity_id}/archive", responses=CHANGE_ERRORS)
async def archive_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Draft, open or closed to archived. An archived opportunity cannot be edited (FR-26)."""
    return OpportunityOut.of(await service.archive(user, opportunity_id))


@institutions_router.get("", responses=error_responses(503))
async def list_institutions(service: Service) -> InstitutionList:
    """The institutions an owner chooses from in the opportunity form (FR-25), by name.
    Public: the names are shown on public opportunity pages too."""
    return InstitutionList(items=[InstitutionOut.of(i) for i in await service.list_institutions()])


@institutions_router.get("/mine", responses=error_responses(401, 403, 503))
async def my_institution(user: User, service: Service) -> InstitutionOut | None:
    """The institution that verified the current account, or ``null``: the one an owner can
    describe."""
    found = await service.my_institution(user)
    return InstitutionOut.of(found) if found else None


@institutions_router.get("/{institution_id}", responses=error_responses(404, 422, 503))
async def get_institution(institution_id: UUID, service: Service) -> InstitutionOut:
    """Public: what students read about the institution of an opportunity."""
    return InstitutionOut.of(await service.get_institution(institution_id))


@institutions_router.patch("/{institution_id}", responses=error_responses(401, 403, 404, 422, 503))
async def update_institution(
    institution_id: UUID, data: InstitutionUpdate, user: User, service: Service
) -> InstitutionOut:
    """Change the type, city, website or description of an institution. An administrator,
    or a verified owner whose institutional e-mail this institution verified."""
    return InstitutionOut.of(await service.update_institution(user, institution_id, data))
