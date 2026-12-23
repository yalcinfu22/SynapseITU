"""The rules of applications (WBS-6.1: FR-30, FR-31, FR-32).

FR-30 a verified, eligible student applies once to an open opportunity, and the owner is told;
applying again shows the existing application. The AI never applies for a student: only the
student's own request creates an application. FR-31 the owner changes the status, the student
withdraws before a decision, every change is recorded and the student is told. FR-32 the
student sees each application's status and history.

The design is in Design Specification, Section 4.3 (state diagram and the applying sequence).
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.applications.models import (
    OWNER_MOVES,
    OWNER_STATUSES,
    STUDENT_MOVES,
    STUDENT_STATUSES,
    Application,
    ApplicationEvent,
    ApplicationView,
    Member,
    MemberView,
    Status,
)
from app.applications.repository import ApplicationRepository
from app.auth.current_user import CurrentUser
from app.eligibility import models as eligibility
from app.eligibility.rules import Verdict, evaluate
from app.errors import ApiError, FieldError, validation_error
from app.opportunities.models import Opportunity


class OpportunityReader(Protocol):
    """WBS-5.1: the opportunity, if the user may see it (404 otherwise); ``for_update`` locks
    it until the transaction ends."""

    async def get(
        self, user: CurrentUser | None, opportunity_id: UUID, *, for_update: bool = False
    ) -> Opportunity: ...


class People(Protocol):
    """Names of accounts and the current members of an opportunity (``memberships``)."""

    async def names(self, user_ids: list[UUID]) -> dict[UUID, str]: ...

    async def members(self, opportunity_id: UUID, today: date) -> list[Member]:
        """Current members, once each, the earliest first."""
        ...


class StudentProfiles(Protocol):
    """The student's profile for the eligibility check. WBS-3.1 (profiles) writes the adapter
    (Design Spec, Section 2, R3); until it exists, applying answers 503 ``not_configured``."""

    async def profile(self, student_id: UUID) -> eligibility.Profile | None: ...


class MembershipRecorder(Protocol):
    """WBS-9.1: an accepted student becomes a member of the opportunity (member label, FR-50)."""

    async def record_membership(self, user_id: UUID, opportunity_id: UUID, start: date) -> None: ...


class ApplicationEvents(Protocol):
    """In the same transaction as the change, for notifications (WBS-12.1, FR-30, FR-31,
    FR-61; topic ``application.status_changed`` in #86).

    ``event`` is the history row of the change: ``event.id`` is the stable identity of the
    notification (its ``transition_id``), ``event.previous_status`` and ``event.new_status``
    say what changed and ``event.actor_id`` who changed it. Recipients: the owner for the
    submission and for a withdrawal by the student; the student for every other change."""

    async def application_submitted(
        self, application: Application, event: ApplicationEvent
    ) -> None: ...

    async def application_status_changed(
        self, application: Application, event: ApplicationEvent
    ) -> None: ...


class NoApplicationEvents:
    async def application_submitted(self, application, event) -> None:
        return None

    async def application_status_changed(self, application, event) -> None:
        return None


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ApplicationService:
    def __init__(
        self,
        repository: ApplicationRepository,
        opportunities: OpportunityReader,
        *,
        profiles: StudentProfiles | None = None,
        memberships: MembershipRecorder | None = None,
        people: People | None = None,
        events: ApplicationEvents | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.repository = repository
        self.opportunities = opportunities
        self.profiles = profiles
        self.memberships = memberships
        self.people = people
        self.events = events or NoApplicationEvents()
        self.clock = clock

    # --- Applying (FR-30) ---

    async def apply(self, user: CurrentUser, opportunity_id: UUID) -> tuple[ApplicationView, bool]:
        """Returns the application and whether it is new (False: the student had applied)."""
        if user.role != "student":
            raise ApiError(403, "forbidden", "Only students apply.")
        if not user.verified:
            raise ApiError(403, "not_verified", "Verify your institutional e-mail to apply.")
        async with self.repository.transaction():
            # Locked until the application is saved: a close or an edit of the opportunity at
            # the same moment waits for it, or makes it wait and then refuses it (review of #73).
            opportunity = await self.opportunities.get(user, opportunity_id, for_update=True)
            existing = await self.repository.find(opportunity.id, user.id)
            if existing is not None:  # FR-30: show the existing application
                return await self._view(existing), False
            now = self.clock()
            if not opportunity.accepts_applications(now):
                raise ApiError(
                    409, "opportunity_not_open", "This opportunity does not accept applications."
                )
            await self._check_eligible(user.id, opportunity, now)
            application, created = await self.repository.add_if_absent(
                Application(
                    id=uuid4(),
                    opportunity_id=opportunity.id,
                    student_id=user.id,
                    status="submitted",
                    created_at=now,
                    updated_at=now,
                )
            )
            if not created:  # another request of the student came first
                return await self._view(application), False
            event = await self._record(application, None, user.id, now)
            await self.events.application_submitted(application, event)
            return await self._view(application), True

    async def _check_eligible(self, student_id: UUID, opportunity: Opportunity, now: datetime):
        """Not eligible, or not checkable because profile data is missing: 409 ``not_eligible``
        with one field error per unmet or unchecked must-have requirement (Section 4.3)."""
        if self.profiles is None:
            raise ApiError(
                503, "not_configured", "Applying needs student profiles, which are not ready yet."
            )
        profile = await self.profiles.profile(student_id)
        if profile is None:
            raise _not_eligible(
                [
                    FieldError(
                        field="profile", code="missing_profile", message="Complete your profile."
                    )
                ]
            )
        evaluation = evaluate(_for_eligibility(opportunity), profile, now.date())
        if evaluation.verdict is Verdict.ELIGIBLE:
            return
        problems = [*evaluation.unmet, *evaluation.cannot_check]
        raise _not_eligible(
            [
                FieldError(
                    field=f"requirements.{r.requirement_id}",
                    code=r.reason or r.status.value,
                    message="This requirement is not met."
                    if r.status.value == "not_met"
                    else "Your profile lacks the data for this requirement.",
                )
                for r in problems
            ]
        )

    # --- Status changes (FR-31) ---

    async def change_status(
        self, user: CurrentUser, application_id: UUID, status: Status
    ) -> ApplicationView:
        """The owner sets under_review, accepted or rejected; the student withdraws before a
        decision. The application is locked, so two changes run one after the other."""
        async with self.repository.transaction():
            application = await self.repository.get(application_id, for_update=True)
            opportunity = await self._opportunity_of(user, application)
            is_owner = opportunity.owner_id == user.id
            if is_owner and status in STUDENT_STATUSES:
                raise ApiError(403, "forbidden", "Only the student can withdraw an application.")
            if not is_owner and status in OWNER_STATUSES:
                raise ApiError(403, "not_owner", "Only the opportunity's owner decides.")
            moves = OWNER_MOVES if is_owner else STUDENT_MOVES
            if status not in moves.get(application.status, set()):
                raise ApiError(
                    409,
                    "invalid_status_change",
                    f"A {application.status} application cannot become {status}.",
                )
            now = self.clock()
            previous = application.status
            application.status = status
            application.updated_at = now
            await self.repository.update(application)
            event = await self._record(application, previous, user.id, now)
            if status == "accepted" and self.memberships is not None:
                await self.memberships.record_membership(
                    application.student_id, application.opportunity_id, now.date()
                )
            await self.events.application_status_changed(application, event)
            return await self._view(application)

    # --- Reading (FR-32 and the owner's list) ---

    async def get(self, user: CurrentUser, application_id: UUID) -> ApplicationView:
        """The student who applied or the opportunity's owner; anyone else gets 404."""
        async with self.repository.transaction():
            application = await self.repository.get(application_id)
            await self._opportunity_of(user, application)
            return await self._view(application)

    async def mine(self, user: CurrentUser) -> list[ApplicationView]:
        """The student's applications, newest first, each with its history (FR-32)."""
        async with self.repository.transaction():
            return await self._views(await self.repository.list_by_student(user.id))

    async def applicants(self, user: CurrentUser, opportunity_id: UUID) -> list[ApplicationView]:
        """The applications to one opportunity, for its owner only (UI-06)."""
        async with self.repository.transaction():
            opportunity = await self.opportunities.get(user, opportunity_id)
            if opportunity.owner_id != user.id:
                raise ApiError(403, "not_owner", "Only the opportunity's owner sees applicants.")
            views = await self._views(await self.repository.list_by_opportunity(opportunity.id))
            if self.people is not None and views:
                names = await self.people.names([v.application.student_id for v in views])
                for view in views:
                    view.student_name = names.get(view.application.student_id)
            return views

    async def members(self, user: CurrentUser | None, opportunity_id: UUID) -> MemberView:
        """How many accepted students the opportunity has; who they are only for its owner
        and for the members themselves (names, no contact data)."""
        async with self.repository.transaction():
            opportunity = await self.opportunities.get(user, opportunity_id)
            if self.people is None:
                return MemberView(count=0, members=None)
            members = await self.people.members(opportunity.id, self.clock().date())
        insider = user is not None and (
            user.id == opportunity.owner_id or any(m.user_id == user.id for m in members)
        )
        return MemberView(count=len(members), members=members if insider else None)

    # --- Helpers ---

    async def _opportunity_of(
        self, user: CurrentUser, application: Application | None
    ) -> Opportunity:
        """The application's opportunity, if the user is its student or its owner."""
        if application is not None:
            opportunity = await self.opportunities.get(None, application.opportunity_id)
            if user.id in (application.student_id, opportunity.owner_id):
                return opportunity
        raise ApiError(404, "application_not_found", "This application does not exist.")

    async def _record(self, application, previous, actor_id, at) -> ApplicationEvent:
        """Writes the history row and returns it, for the event of the change."""
        event = ApplicationEvent(
            id=uuid4(),
            application_id=application.id,
            actor_id=actor_id,
            previous_status=previous,
            new_status=application.status,
            occurred_at=at,
        )
        await self.repository.add_event(event)
        return event

    async def _view(self, application: Application) -> ApplicationView:
        return (await self._views([application]))[0]

    async def _views(self, applications: list[Application]) -> list[ApplicationView]:
        history = await self.repository.history([a.id for a in applications])
        return [ApplicationView(a, history[a.id]) for a in applications]


def _not_eligible(fields: list[FieldError]) -> ApiError:
    error = validation_error(fields)
    return ApiError(409, "not_eligible", "You are not eligible for this opportunity.", error.fields)


def _for_eligibility(opportunity: Opportunity) -> eligibility.Opportunity:
    """The opportunity in the form the eligibility rules (WBS-7.1) read."""
    return eligibility.Opportunity(
        id=str(opportunity.id),
        title=opportunity.title,
        description=opportunity.description,
        status=opportunity.status,
        deadline=opportunity.deadline.date(),
        requirements=[
            eligibility.Requirement(
                id=str(r.id),
                rule_type=r.rule_type,
                threshold=r.threshold,
                must_have=r.must_have,
                weight=r.weight,
            )
            for r in opportunity.requirements
        ],
    )
