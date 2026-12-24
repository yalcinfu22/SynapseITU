"""The rules of opportunity management (WBS-5.1: FR-25, FR-26, FR-27; FR-08 for ownership).

Status changes:

    draft --publish--> open <--reopen-- closed
      |                 |  --close-->     |
      +-----------------+---archive-------+--> archived (final; no edits)

Reopening needs a deadline in the future, as publishing does. It does not emit the
"published" event again: the opportunity's board already exists.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.auth.current_user import CurrentUser
from app.errors import ApiError, FieldError, validation_error
from app.opportunities.models import Institution, Opportunity, Requirement, Status
from app.opportunities.repository import OpportunityRepository
from app.opportunities.schemas import (
    InstitutionUpdate,
    OpportunityCreate,
    OpportunityUpdate,
    RequirementIn,
)


class OpportunityEvents(Protocol):
    """What other modules hear about. WBS-9.1 creates the opportunity's board (FR-27)."""

    async def opportunity_published(self, opportunity: Opportunity) -> None: ...


class NoOpportunityEvents:
    async def opportunity_published(self, opportunity: Opportunity) -> None:
        return None


# action -> (statuses it starts from, status it ends in)
TRANSITIONS: dict[str, tuple[frozenset[Status], Status]] = {
    "publish": (frozenset({"draft"}), "open"),
    "close": (frozenset({"open"}), "closed"),
    "reopen": (frozenset({"closed"}), "open"),
    "archive": (frozenset({"draft", "open", "closed"}), "archived"),
}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _requirements(items: list[RequirementIn]) -> list[Requirement]:
    return [
        Requirement(
            id=uuid4(),
            rule_type=r.rule_type,
            threshold=r.threshold,
            must_have=r.must_have,
            weight=r.weight,
        )
        for r in items
    ]


class OpportunityService:
    def __init__(
        self,
        repository: OpportunityRepository,
        events: OpportunityEvents | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.repository = repository
        self.events = events or NoOpportunityEvents()
        self.clock = clock

    # --- Reading ---

    # Every public method runs in one repository transaction (repository.py).

    async def get(
        self, user: CurrentUser | None, opportunity_id: UUID, *, for_update: bool = False
    ) -> Opportunity:
        """``for_update`` locks the opportunity until the caller's transaction ends: applying
        (WBS-6.1) then runs one after the other with a close or an edit, which lock it too."""
        async with self.repository.transaction():
            return await self._visible(user, opportunity_id, for_update=for_update)

    async def list_mine(self, user: CurrentUser) -> list[Opportunity]:
        async with self.repository.transaction():
            return await self.repository.list_by_owner(user.id)

    async def list_open(self) -> list[Opportunity]:
        """Every open opportunity with its requirements, newest first: what eligibility
        (WBS-7.1), AI search (8.2) and the chatbot tools (10.3) search in."""
        async with self.repository.transaction():
            return await self.repository.list_open()

    async def list_institutions(self) -> list[Institution]:
        """The institutions an owner can choose in the opportunity form (FR-25)."""
        async with self.repository.transaction():
            return await self.repository.list_institutions()

    async def get_institution(self, institution_id: UUID) -> Institution:
        async with self.repository.transaction():
            found = await self.repository.get_institution(institution_id)
        if found is None:
            raise ApiError(404, "institution_not_found", "This institution does not exist.")
        return found

    async def my_institution(self, user: CurrentUser) -> Institution | None:
        """The institution that verified the owner's account: the one they can describe."""
        async with self.repository.transaction():
            institution_id = await self.repository.account_institution(user.id)
            if institution_id is None:
                return None
            return await self.repository.get_institution(institution_id)

    async def update_institution(
        self, user: CurrentUser, institution_id: UUID, data: InstitutionUpdate
    ) -> Institution:
        """An administrator, or a verified owner of this institution (their institutional
        e-mail verified it), changes what students read about it on its opportunities."""
        async with self.repository.transaction():
            institution = await self.repository.get_institution(institution_id, for_update=True)
            if institution is None:
                raise ApiError(404, "institution_not_found", "This institution does not exist.")
            if user.role != "admin":
                self._check_can_publish_opportunities(user)
                if await self.repository.account_institution(user.id) != institution_id:
                    raise ApiError(
                        403,
                        "not_institution_member",
                        "Only owners verified by this institution can describe it.",
                    )
            changes = {name: getattr(data, name) for name in data.model_fields_set}
            institution = replace(institution, **changes)
            await self.repository.save_institution(institution)
            return institution

    # --- Creating and editing ---

    async def create(self, user: CurrentUser, data: OpportunityCreate) -> Opportunity:
        self._check_can_publish_opportunities(user)
        now = self.clock()
        status: Status = "open" if data.publish else "draft"
        opportunity = Opportunity(
            id=uuid4(),
            owner_id=user.id,
            institution_id=data.institution_id,
            title=data.title,
            description=data.description,
            deadline=data.deadline,
            status=status,
            created_at=now,
            updated_at=now,
            published_at=now if data.publish else None,
            requirements=_requirements(data.requirements),
            work_time=data.work_time,
            location_type=data.location_type,
            city=data.city,
            project_status=data.project_status,
            tags=list(data.tags),
            contact=data.contact.stored() if data.contact else None,
        )
        async with self.repository.transaction():
            await self._check_fields(opportunity)
            await self.repository.add(opportunity)
            if data.publish:  # the board is created in the same transaction (WBS-14.7)
                await self.events.opportunity_published(opportunity)
        return opportunity

    async def update(
        self, user: CurrentUser, opportunity_id: UUID, data: OpportunityUpdate
    ) -> Opportunity:
        async with self.repository.transaction():
            opportunity = await self._own(user, opportunity_id)
            if opportunity.status == "archived":
                raise ApiError(
                    409, "opportunity_archived", "An archived opportunity cannot be edited."
                )
            sent = data.model_fields_set
            for name in ("title", "description", "institution_id", "deadline"):
                if name in sent:
                    setattr(opportunity, name, getattr(data, name))
            if "requirements" in sent and data.requirements is not None:
                opportunity.requirements = _requirements(data.requirements)
            for name in ("work_time", "location_type", "city", "project_status"):
                if name in sent:
                    setattr(opportunity, name, getattr(data, name))
            if "tags" in sent:
                opportunity.tags = list(data.tags)
            if "contact" in sent:
                opportunity.contact = data.contact.stored() if data.contact else None
            if opportunity.location_type == "remote":
                opportunity.city = None  # a city left from before does not apply any more
            await self._check_fields(opportunity)
            opportunity.updated_at = self.clock()
            await self.repository.update(opportunity)
        return opportunity

    # --- Status changes ---

    async def publish(self, user: CurrentUser, opportunity_id: UUID) -> Opportunity:
        return await self._change_status(user, opportunity_id, "publish")

    async def close(self, user: CurrentUser, opportunity_id: UUID) -> Opportunity:
        return await self._change_status(user, opportunity_id, "close")

    async def reopen(self, user: CurrentUser, opportunity_id: UUID) -> Opportunity:
        return await self._change_status(user, opportunity_id, "reopen")

    async def archive(self, user: CurrentUser, opportunity_id: UUID) -> Opportunity:
        return await self._change_status(user, opportunity_id, "archive")

    async def _change_status(
        self, user: CurrentUser, opportunity_id: UUID, action: str
    ) -> Opportunity:
        async with self.repository.transaction():
            opportunity = await self._own(user, opportunity_id)
            sources, target = TRANSITIONS[action]
            if opportunity.status not in sources:
                raise ApiError(
                    409,
                    "invalid_status_change",
                    f"A {opportunity.status} opportunity cannot be changed with '{action}'.",
                )
            now = self.clock()
            opportunity.status = target
            opportunity.updated_at = now
            if target == "open":  # publish or reopen: the deadline must be in the future
                await self._check_fields(opportunity)
            if action == "publish":
                opportunity.published_at = opportunity.published_at or now
            await self.repository.update(opportunity)
            if action == "publish":  # the board is created in the same transaction (WBS-14.7)
                await self.events.opportunity_published(opportunity)
        return opportunity

    # --- Checks ---

    def _check_can_publish_opportunities(self, user: CurrentUser) -> None:
        if user.role != "owner" or user.suspended:
            raise ApiError(403, "forbidden", "Only opportunity owners can do this.")
        if not user.verified:
            raise ApiError(403, "not_verified", "Verify your institutional e-mail first.")

    async def _visible(
        self, user: CurrentUser | None, opportunity_id: UUID, *, for_update: bool = False
    ) -> Opportunity:
        opportunity = await self.repository.get(opportunity_id, for_update=for_update)
        if opportunity is None or not opportunity.visible_to(user):
            raise ApiError(404, "opportunity_not_found", "This opportunity does not exist.")
        return opportunity

    async def _own(self, user: CurrentUser, opportunity_id: UUID) -> Opportunity:
        """The opportunity, locked until the transaction ends, if the user is its owner
        (FR-08). The lock makes two changes to one opportunity run one after the other."""
        self._check_can_publish_opportunities(user)
        opportunity = await self._visible(user, opportunity_id, for_update=True)
        if opportunity.owner_id != user.id:
            raise ApiError(403, "not_owner", "Only the owner of this opportunity can change it.")
        return opportunity

    async def _check_fields(self, opportunity: Opportunity) -> None:
        """Checks that need the database or the clock; all errors are returned together."""
        errors: list[FieldError] = []
        if not await self.repository.institution_exists(opportunity.institution_id):
            errors.append(
                FieldError(
                    field="institution_id",
                    code="unknown_institution",
                    message="This institution does not exist.",
                )
            )
        if opportunity.status == "open" and opportunity.deadline <= self.clock():
            errors.append(
                FieldError(
                    field="deadline",
                    code="deadline_in_past",
                    message="The deadline must be in the future.",
                )
            )
        if errors:
            raise validation_error(errors)
