"""The WBS-6.1 and WBS-9.1 callbacks run in the source unit of work."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import text

from app.db import AsyncSession
from app.notifications.events import (
    AnswerEvent,
    ApplicationStatusEvent,
    ApplicationSubmittedEvent,
    InterestEvent,
)
from app.outbox import enqueue_notification

if TYPE_CHECKING:
    from app.applications.models import (
        Application,
        ApplicationEvent,
        InterestRequest,
        InterestStatus,
    )
    from app.boards.models import Post, Report
    from app.boards.service import BoardEvents

type Session = Callable[[], AsyncSession]


class ApplicationNotifications:
    """Pass the same Database.session callable used by SqlApplicationRepository."""

    def __init__(self, session: Session):
        self._session = session

    async def application_submitted(
        self, application: Application, event: ApplicationEvent
    ) -> None:
        if event.previous_status is not None or event.new_status != "submitted":
            raise ValueError("Expected the application submission event.")
        if event.application_id != application.id or event.new_status != application.status:
            raise ValueError("Application event does not match the source change.")
        if event.actor_id is None:
            return
        db = self._session()
        owner = await db.scalar(
            text("SELECT owner_id FROM opportunities WHERE id=:id"),
            {"id": application.opportunity_id},
        )
        # The owner receives the application and the student gets a confirmation (#178).
        sides: list[tuple[UUID | None, Literal["owner", "student"]]] = [
            (owner, "owner"),
            (application.student_id, "student"),
        ]
        for recipient, side in sides:
            if recipient is None:
                continue
            payload = ApplicationSubmittedEvent(
                recipient_id=recipient, application_id=application.id, side=side
            )
            await enqueue_notification(db, "application.submitted", payload.model_dump_json())

    async def application_status_changed(
        self,
        application: Application,
        event: ApplicationEvent,
    ) -> None:
        if event.previous_status is None or event.previous_status == event.new_status:
            raise ValueError("Expected a recorded application transition.")
        await self._publish(application, event, to_owner=event.new_status == "withdrawn")

    async def _publish(
        self,
        application: Application,
        event: ApplicationEvent,
        *,
        to_owner: bool,
    ) -> None:
        if event.application_id != application.id or event.new_status != application.status:
            raise ValueError("Application event does not match the source change.")
        if event.actor_id is None:
            return
        db = self._session()
        recipient = application.student_id
        if to_owner:
            recipient = await db.scalar(
                text("SELECT owner_id FROM opportunities WHERE id=:id"),
                {"id": application.opportunity_id},
            )
        if recipient is None or recipient == event.actor_id:
            return
        payload = ApplicationStatusEvent(
            recipient_id=recipient,
            application_id=application.id,
            transition_id=event.id,
        )
        await enqueue_notification(db, "application.status_changed", payload.model_dump_json())


class InterestNotifications:
    """Use the stored request ID and the single transition out of pending."""

    def __init__(self, session: Session):
        self._session = session

    async def interest_request_sent(self, request: InterestRequest) -> None:
        if request.status != "pending":
            raise ValueError("Expected a pending interest request.")
        await self._publish(request, request.receiver(), "sent")

    async def interest_request_decided(
        self,
        request: InterestRequest,
        previous: InterestStatus,
    ) -> None:
        phase = request.status
        if previous != "pending" or phase not in ("accepted", "declined", "withdrawn"):
            raise ValueError("Expected a recorded interest decision.")
        recipient = request.receiver() if phase == "withdrawn" else request.sender()
        await self._publish(request, recipient, phase)

    async def _publish(
        self,
        request: InterestRequest,
        recipient: UUID,
        phase: Literal["sent", "accepted", "declined", "withdrawn"],
    ) -> None:
        if request.sender() == request.receiver():
            return
        payload = InterestEvent(recipient_id=recipient, request_id=request.id, phase=phase)
        await enqueue_notification(self._session(), "interest.changed", payload.model_dump_json())


class BoardNotifications:
    """Add answer notices while preserving the board's other event consumer."""

    def __init__(self, session: Session, downstream: BoardEvents):
        self._session = session
        self._downstream = downstream

    async def post_created(self, post: Post) -> None:
        await self._downstream.post_created(post)
        if post.kind != "reply" or post.parent_id is None or post.author_id is None:
            return
        db = self._session()
        parent = (
            await db.execute(
                text("""
                SELECT author_id, kind FROM posts
                WHERE id=:parent AND board_id=:board AND kind IN ('question','discussion')
                  AND visibility='visible'
            """),
                {"parent": post.parent_id, "board": post.board_id},
            )
        ).one_or_none()
        if parent is None or parent.author_id is None or parent.author_id == post.author_id:
            return
        payload = AnswerEvent(
            recipient_id=parent.author_id, reply_id=post.id, parent_kind=parent.kind
        )
        await enqueue_notification(db, "board.answer_created", payload.model_dump_json())

    async def vote_changed(
        self,
        post: Post,
        voter_id: UUID,
        previous: int | None,
        current: int | None,
    ) -> None:
        await self._downstream.vote_changed(post, voter_id, previous, current)

    async def answer_accepted(self, question: Post, answer: Post) -> None:
        await self._downstream.answer_accepted(question, answer)

    async def report_created(self, report: Report) -> None:
        await self._downstream.report_created(report)
