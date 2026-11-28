"""HTTP routes of opportunity management (WBS-5.1). Conventions: ADR-0004."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.auth.current_user import CurrentUser, get_current_user, get_optional_user
from app.errors import ERROR_RESPONSES
from app.opportunities.schemas import (
    OpportunityCreate,
    OpportunityList,
    OpportunityOut,
    OpportunityUpdate,
)
from app.opportunities.service import OpportunityService

router = APIRouter(prefix="/opportunities", tags=["opportunities"], responses=ERROR_RESPONSES)


def get_opportunity_service(request: Request) -> OpportunityService:
    return request.app.state.opportunity_service


Service = Annotated[OpportunityService, Depends(get_opportunity_service)]
User = Annotated[CurrentUser, Depends(get_current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(get_optional_user)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_opportunity(
    data: OpportunityCreate, user: User, service: Service
) -> OpportunityOut:
    """Create an opportunity as a draft, or publish it as open (FR-25)."""
    return OpportunityOut.of(await service.create(user, data))


@router.get("/mine")
async def list_my_opportunities(user: User, service: Service) -> OpportunityList:
    """The current owner's opportunities, drafts included, newest first."""
    return OpportunityList(items=[OpportunityOut.of(o) for o in await service.list_mine(user)])


@router.get("/{opportunity_id}")
async def get_opportunity(
    opportunity_id: UUID, user: OptionalUser, service: Service
) -> OpportunityOut:
    """Anyone can read a published opportunity; only the owner can read a draft."""
    return OpportunityOut.of(await service.get(user, opportunity_id))


@router.patch("/{opportunity_id}")
async def update_opportunity(
    opportunity_id: UUID, data: OpportunityUpdate, user: User, service: Service
) -> OpportunityOut:
    """Change the fields that are sent (FR-26). ``requirements`` replaces the whole list."""
    return OpportunityOut.of(await service.update(user, opportunity_id, data))


@router.post("/{opportunity_id}/publish")
async def publish_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Draft to open. Creates the opportunity's board through WBS-9.1 (FR-27)."""
    return OpportunityOut.of(await service.publish(user, opportunity_id))


@router.post("/{opportunity_id}/close")
async def close_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Open to closed: no new applications; still visible to discovery (FR-26)."""
    return OpportunityOut.of(await service.close(user, opportunity_id))


@router.post("/{opportunity_id}/reopen")
async def reopen_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Closed to open again. The deadline must be in the future."""
    return OpportunityOut.of(await service.reopen(user, opportunity_id))


@router.post("/{opportunity_id}/archive")
async def archive_opportunity(opportunity_id: UUID, user: User, service: Service) -> OpportunityOut:
    """Draft, open or closed to archived. An archived opportunity cannot be edited (FR-26)."""
    return OpportunityOut.of(await service.archive(user, opportunity_id))
