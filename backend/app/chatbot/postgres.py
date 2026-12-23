"""Private PostgreSQL conversations, using the caller's transaction."""

import json
from dataclasses import asdict
from uuid import UUID, uuid4

from app.chatbot.service import ChatResult, Outcome
from app.chatbot.store import Source, StoredMessage
from app.errors import ApiError


def parse_id(value: str) -> UUID | None:
    try:
        return UUID(value)
    except (TypeError, ValueError, AttributeError):
        return None


class PostgresConversationStore:
    def __init__(self, connection):
        self.connection = connection

    async def create(self, student_id: str) -> str:
        identifier = uuid4()
        await self.connection.execute(
            "INSERT INTO conversations(id,student_id) VALUES($1,$2)",
            identifier,
            UUID(student_id),
        )
        return str(identifier)

    async def owner(self, conversation_id: str) -> str | None:
        identifier = parse_id(conversation_id)
        if identifier is None:
            return None
        owner = await self.connection.fetchval(
            "SELECT student_id FROM conversations WHERE id=$1", identifier
        )
        return str(owner) if owner is not None else None

    async def messages(self, conversation_id: str, *, last: int) -> list[StoredMessage]:
        rows = await self.connection.fetch(
            """SELECT role,text,kind,sources::text AS sources FROM (
                SELECT id,role,text,kind,sources FROM chat_messages
                WHERE conversation_id=$1 ORDER BY id DESC LIMIT $2
            ) AS recent ORDER BY id""",
            UUID(conversation_id),
            last,
        )
        return [
            StoredMessage(
                row["role"],
                row["text"],
                row["kind"],
                [Source(**s) for s in json.loads(row["sources"])],
            )
            for row in rows
        ]

    async def question_count(self, conversation_id: str) -> int:
        return await self.connection.fetchval(
            "SELECT count(*) FROM chat_messages WHERE conversation_id=$1 AND role='user'",
            UUID(conversation_id),
        )

    async def append(self, conversation_id: str, message: StoredMessage) -> None:
        await self.connection.execute(
            """INSERT INTO chat_messages(conversation_id,role,text,kind,sources)
               VALUES($1,$2,$3,$4,$5::jsonb)""",
            UUID(conversation_id),
            message.role,
            message.text,
            message.kind,
            json.dumps([asdict(source) for source in message.sources]),
        )

    async def run_counted(self, conversation_id: str) -> bool:
        return bool(
            await self.connection.fetchval(
                "SELECT run_counted FROM conversations WHERE id=$1", UUID(conversation_id)
            )
        )

    async def mark_run_counted(self, conversation_id: str) -> None:
        await self.connection.execute(
            "UPDATE conversations SET run_counted=true WHERE id=$1", UUID(conversation_id)
        )

    async def receipt(self, student_id, conversation_id, question, key) -> ChatResult | None:
        row = await self.connection.fetchrow(
            """SELECT requested_conversation, question, result::text AS result
               FROM chat_turn_receipts WHERE student_id=$1 AND request_id=$2""",
            UUID(student_id),
            UUID(key),
        )
        if row is None:
            return None
        if (
            row["requested_conversation"] != (UUID(conversation_id) if conversation_id else None)
            or row["question"] != question
        ):
            raise ApiError(
                409, "chat_key_reused", "Use a new request key for a different question."
            )
        value = json.loads(row["result"])
        value["sources"] = [Source(**s) for s in value["sources"]]
        value["outcome"] = Outcome(value["outcome"])
        return ChatResult(**value)

    async def save_receipt(self, student_id, conversation_id, question, key, result: ChatResult):
        await self.connection.execute(
            """INSERT INTO chat_turn_receipts
               (student_id, request_id, requested_conversation, conversation_id, question, result)
               VALUES($1,$2,$3,$4,$5,$6::jsonb)""",
            UUID(student_id),
            UUID(key),
            UUID(conversation_id) if conversation_id else None,
            UUID(result.conversation_id),
            question,
            json.dumps(asdict(result)),
        )
