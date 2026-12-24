"""The rules of interest requests (WBS-6.1, part 2: FR-33).

A verified student or owner sends an interest request, with an optional message, about one
opportunity, to the other side: a student to the opportunity's owner, an owner to a student
about their own opportunity. While the two have a pending request for the opportunity, sending
again returns that request instead of a new one. The receiver accepts or declines; an
unanswered request stays pending and its sender may withdraw it. Both sides are told
(events, for notifications WBS-12.1, FR-61).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from app.applications.models import Contact, InterestRequest, InterestStatus
from app.applications.repository import ConcurrentChange, InterestRequestRepository
from app.applications.schemas import InterestCreate
from app.applications.service import OpportunityReader
from app.auth.current_user import CurrentUser
from app.auth.user_directory import UserDirectory
from app.errors import ApiError, FieldError, validation_error


class InterestRequestEvents(Protocol):
    """In the same transaction as the change (notifications, WBS-12.1)."""

    async def interest_request_sent(self, request: InterestRequest) -> None: ...

    async def interest_request_decided(
        self, request: InterestRequest, previous: InterestStatus
    ) -> None: ...


class NoInterestRequestEvents:
    async def interest_request_sent(self, request: InterestRequest) -> None:
        return None

    async def interest_request_decided(self, request, previous) -> None:
        return None


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ContactDirectory(Protocol):
    """Name and e-mail address of accounts, read in the caller's transaction."""

    async def contacts(self, user_ids: list[UUID]) -> dict[UUID, tuple[str, str]]: ...


class InterestRequestService:
    def __init__(
        self,
        repository: InterestRequestRepository,
        opportunities: OpportunityReader,
        *,
        directory: UserDirectory,
        contacts: ContactDirectory | None = None,
        events: InterestRequestEvents | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        """``directory`` checks the recipient (UC-10, #109). It is required: without it the
        service cannot tell whether the person written to is a verified, active student or
        owner. Give it the same ``Database`` as the repository, so the check and the saved
        request are one transaction."""
        self.repository = repository
        self.opportunities = opportunities
        self.directory = directory
        self.contacts = contacts
        self.events = events or NoInterestRequestEvents()
        self.clock = clock

    async def send(
        self, user: CurrentUser, opportunity_id: UUID, data: InterestCreate
    ) -> tuple[InterestRequest, bool]:
        """Returns the request and whether it is new (False: the pending one, FR-33)."""
        if user.role not in ("student", "owner"):
            raise ApiError(403, "forbidden", "Only students and owners send interest requests.")
        if not user.verified:
            raise ApiError(403, "not_verified", "Verify your institutional e-mail first.")
        async with self.repository.transaction():
            opportunity = await self.opportunities.get(user, opportunity_id)
            if opportunity.published_at is None or opportunity.status == "archived":
                raise ApiError(
                    409, "opportunity_not_available", "This opportunity takes no interest requests."
                )
            if user.role == "student":
                if data.student_id is not None:
                    raise validation_error(
                        [_field("student_id", "not_allowed", "A student writes to the owner.")]
                    )
                if opportunity.owner_id is None:
                    raise ApiError(409, "no_owner", "This opportunity has no owner to contact.")
                student_id, owner_id = user.id, opportunity.owner_id
            else:
                if opportunity.owner_id != user.id:
                    raise ApiError(403, "not_owner", "Only the opportunity's owner writes here.")
                if data.student_id is None:
                    raise validation_error(
                        [_field("student_id", "missing", "Choose the student to contact.")]
                    )
                if data.student_id == user.id:
                    raise validation_error(
                        [_field("student_id", "self", "You cannot send a request to yourself.")]
                    )
                student_id, owner_id = data.student_id, user.id
            await self._check_recipient(user, student_id, owner_id)
            now = self.clock()
            request = InterestRequest(
                id=uuid4(),
                opportunity_id=opportunity.id,
                student_id=student_id,
                owner_id=owner_id,
                initiator=user.role,
                message=data.message,
                status="pending",
                created_at=now,
                updated_at=now,
            )
            try:
                stored, created = await self.repository.add_if_no_pending(request)
            except LookupError:
                raise ApiError(404, "student_not_found", "This student does not exist.") from None
            except ConcurrentChange:
                raise ApiError(
                    409, "try_again", "The request changed at the same moment; send it again."
                ) from None
            if created:
                await self.events.interest_request_sent(stored)
            return stored, created

    async def _check_recipient(self, user: CurrentUser, student_id: UUID, owner_id: UUID) -> None:
        """The person written to must be a verified, active student or owner (UC-10, #109).

        The sender was checked from the login. The lookup locks the recipient's user row
        until the request is saved, so a suspension or role change at the same moment waits
        (#173). Before the pending-request lookup too: an existing request is not shown to
        someone who may no longer write to this recipient.
        """
        if user.role == "owner":
            recipient = await self.directory.get(student_id)
            if recipient is None or recipient.role != "student":
                # One answer for both, so the endpoint cannot be used to probe accounts.
                raise ApiError(404, "student_not_found", "This student does not exist.")
        else:
            recipient = await self.directory.get(owner_id)
            if recipient is None or recipient.role != "owner":
                raise ApiError(
                    409, "recipient_unavailable", "This opportunity's owner cannot be contacted."
                )
        if recipient.suspended:
            raise ApiError(409, "recipient_unavailable", "This person cannot be contacted now.")
        if not recipient.verified:
            raise ApiError(
                409, "recipient_not_verified", "This person has not verified their e-mail yet."
            )

    async def decide(
        self,
        user: CurrentUser,
        request_id: UUID,
        decision: Literal["accepted", "declined", "withdrawn"],
    ) -> InterestRequest:
        """The receiver accepts or declines; the sender withdraws. Only a pending request
        changes, and it is locked while it does."""
        async with self.repository.transaction():
            request = await self._participant(user, request_id, for_update=True)
            if decision == "withdrawn" and user.id != request.sender():
                raise ApiError(403, "not_sender", "Only the sender can withdraw the request.")
            if decision != "withdrawn" and user.id != request.receiver():
                raise ApiError(403, "not_receiver", "Only the receiver can answer the request.")
            if request.status != "pending":
                raise ApiError(
                    409, "invalid_status_change", f"A {request.status} request does not change."
                )
            previous = request.status
            now = self.clock()
            request.status = decision
            request.updated_at = request.decided_at = now
            await self.repository.update(request)
            await self.events.interest_request_decided(request, previous)
            return request

    async def get(self, user: CurrentUser, request_id: UUID) -> InterestRequest:
        async with self.repository.transaction():
            return await self._participant(user, request_id)

    async def mine(self, user: CurrentUser) -> list[InterestRequest]:
        """Sent and received, newest first."""
        async with self.repository.transaction():
            return await self.repository.list_for(user.id)

    async def other_parties(
        self, user: CurrentUser, requests: list[InterestRequest]
    ) -> dict[UUID, Contact]:
        """For each request of the user, the other person: the name, and the e-mail address
        once the request is accepted. Empty without a contact directory."""
        mine = [r for r in requests if user.id in (r.student_id, r.owner_id)]
        if self.contacts is None or not mine:
            return {}
        other = {r.id: r.owner_id if user.id == r.student_id else r.student_id for r in mine}
        async with self.repository.transaction():
            known = await self.contacts.contacts(sorted(set(other.values())))
        result: dict[UUID, Contact] = {}
        for r in mine:
            found = known.get(other[r.id])
            if found is not None:
                name, email = found
                result[r.id] = Contact(name, email if r.status == "accepted" else None)
        return result

    async def _participant(
        self, user: CurrentUser, request_id: UUID, *, for_update: bool = False
    ) -> InterestRequest:
        """The request, if the user is one of its two people; anyone else gets 404."""
        request = await self.repository.get(request_id, for_update=for_update)
        if request is None or user.id not in (request.student_id, request.owner_id):
            raise ApiError(404, "interest_request_not_found", "This request does not exist.")
        return request


def _field(name: str, code: str, message: str) -> FieldError:
    return FieldError(field=name, code=code, message=message)
