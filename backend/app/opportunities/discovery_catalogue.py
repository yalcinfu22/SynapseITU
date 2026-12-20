"""Opportunity-owner read interface proposed for the separate Discovery service."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.opportunities.db_repository import institutions, opportunities


@dataclass(frozen=True)
class PublishedCandidate:
    opportunity_id: UUID
    title: str
    institution: str
    description: str
    status: str
    published_at: datetime
    deadline: datetime


class PublishedCatalogue:
    """Bound the query and exclude drafts without consulting eligibility."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def read(self, *, limit: int) -> list[PublishedCandidate]:
        if type(limit) is not int or limit < 1:
            raise ValueError("Invalid publication reader limit.")
        o, i = opportunities.c, institutions.c
        statement = (
            select(
                o.id.label("opportunity_id"),
                o.title,
                i.name.label("institution"),
                o.description,
                o.status,
                o.published_at,
                o.deadline,
            )
            .select_from(opportunities.join(institutions, o.institution_id == i.id))
            .where(o.status.in_(("open", "closed", "archived")), o.published_at.is_not(None))
            .order_by(o.id)
            .limit(limit)
        )
        async with self._sessions.begin() as session:
            rows = (await session.execute(statement)).mappings().all()
            return [PublishedCandidate(**row) for row in rows]
