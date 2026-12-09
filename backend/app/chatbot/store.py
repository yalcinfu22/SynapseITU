"""Conversations and their messages (WBS-10.3; Design Spec 4.5.2).

The chatbot owns these two tables (R2): ``conversations`` and ``chat_messages``. The database
store comes with their migration (WBS-14.7 plan). ``InMemoryConversationStore`` is for unit tests
and the local chat demo; the app does not wire it (R3, D9).
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import uuid4


@dataclass(frozen=True)
class Source:
    """A record that an answer used. The page makes the link from type and id (NFR-24)."""

    type: str  # opportunity, program, lab or position
    id: str
    title: str
    source_url: str | None = None


@dataclass(frozen=True)
class StoredMessage:
    role: Literal["user", "assistant"]
    text: str
    kind: str | None = None  # assistant only: answer, clarify or not_in_data
    sources: list[Source] = field(default_factory=list)


class ConversationStore(Protocol):
    async def create(self, student_id: str) -> str: ...

    async def owner(self, conversation_id: str) -> str | None: ...

    async def messages(self, conversation_id: str, *, last: int) -> list[StoredMessage]: ...

    async def question_count(self, conversation_id: str) -> int: ...

    async def append(self, conversation_id: str, message: StoredMessage) -> None: ...

    async def run_counted(self, conversation_id: str) -> bool:
        """Whether an AI run of this conversation is settled (FR-59)."""
        ...

    async def mark_run_counted(self, conversation_id: str) -> None: ...


class InMemoryConversationStore:
    def __init__(self) -> None:
        self._owners: dict[str, str] = {}
        self._messages: dict[str, list[StoredMessage]] = {}
        self._counted: set[str] = set()

    async def create(self, student_id: str) -> str:
        conversation_id = uuid4().hex
        self._owners[conversation_id] = student_id
        self._messages[conversation_id] = []
        return conversation_id

    async def owner(self, conversation_id: str) -> str | None:
        return self._owners.get(conversation_id)

    async def messages(self, conversation_id: str, *, last: int) -> list[StoredMessage]:
        return self._messages.get(conversation_id, [])[-last:]

    async def question_count(self, conversation_id: str) -> int:
        return sum(m.role == "user" for m in self._messages.get(conversation_id, []))

    async def append(self, conversation_id: str, message: StoredMessage) -> None:
        self._messages[conversation_id].append(message)

    async def run_counted(self, conversation_id: str) -> bool:
        return conversation_id in self._counted

    async def mark_run_counted(self, conversation_id: str) -> None:
        self._counted.add(conversation_id)
