"""Request and response bodies of the chat API (WBS-10.3; Design Spec 4.5.4; ADR-0004)."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.chatbot.service import ChatResult
from app.chatbot.store import Source, StoredMessage

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class SendIn(BaseModel):
    conversation_id: str | None = None  # None starts a new conversation
    text: Question
    key: UUID  # one key for one request: a new conversation reserves one AI run (FR-59)


class StartOut(BaseModel):
    conversation_id: str


class SourceOut(BaseModel):
    """A record that the answer used; the page makes the link (NFR-24)."""

    type: str
    id: str
    title: str
    source_url: str | None

    @classmethod
    def of(cls, source: Source) -> "SourceOut":
        return cls(type=source.type, id=source.id, title=source.title, source_url=source.source_url)


class MessageOut(BaseModel):
    kind: str  # answer, clarify or not_in_data
    language: str
    text: str
    sources: list[SourceOut]


class SendOut(BaseModel):
    """Every outcome is a 200: switch off, limit reached and a full conversation are the
    alternative flows of UC-15, not errors. ``message`` is set only for ``ok``."""

    outcome: str
    conversation_id: str | None
    message: MessageOut | None

    @classmethod
    def of(cls, result: ChatResult) -> "SendOut":
        message = None
        if result.kind is not None:
            message = MessageOut(
                kind=result.kind,
                language=result.language or "",
                text=result.text or "",
                sources=[SourceOut.of(s) for s in result.sources],
            )
        return cls(outcome=result.outcome, conversation_id=result.conversation_id, message=message)


class HistoryMessageOut(BaseModel):
    role: str
    text: str
    kind: str | None
    sources: list[SourceOut]

    @classmethod
    def of(cls, message: StoredMessage) -> "HistoryMessageOut":
        return cls(
            role=message.role,
            text=message.text,
            kind=message.kind,
            sources=[SourceOut.of(s) for s in message.sources],
        )


class HistoryOut(BaseModel):
    conversation_id: str
    messages: list[HistoryMessageOut]
