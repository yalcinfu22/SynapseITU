"""The eligibility store over PostgreSQL (WBS-7.1, #46; ADR-0003).

One adapter for the port ``Store`` of the eligibility service:

- The open opportunities come through ``OpportunityService.list_open()`` of WBS-5.1, so this
  module reads no opportunity table. It adds the institution name, which the search filter and
  the result need.
- The profile comes from the table ``student_profiles`` of the baseline (WBS-14.3). The profile
  module (WBS-3.1) writes it; this module only reads the two sections that the rules use.

The profile contract of WBS-14.7 has no language section yet, so ``Profile.languages`` is
empty and a language requirement gives "cannot be checked" with ``missing_profile_data``.
"""

from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import text

from app.db import Database
from app.eligibility.models import Education, Opportunity, Profile, Requirement
from app.errors import ApiError
from app.opportunities import models as stored

INSTITUTION_NAMES = text("SELECT id, name FROM institutions WHERE id = ANY(:ids)")
PROFILE = text("SELECT education, skills FROM student_profiles WHERE user_id = :user_id")
MARKS = text(
    "SELECT opportunity_id, created_at FROM hidden_opportunities WHERE student_id = :student_id"
)
HIDE = text(
    "INSERT INTO hidden_opportunities (student_id, opportunity_id) "
    "VALUES (:student_id, :opportunity_id) ON CONFLICT DO NOTHING"
)
SHOW = text(
    "DELETE FROM hidden_opportunities "
    "WHERE student_id = :student_id AND opportunity_id = :opportunity_id"
)


class OpenOpportunities(Protocol):
    """The part of ``OpportunityService`` (WBS-5.1) that this store uses."""

    async def list_open(self) -> list[stored.Opportunity]: ...

    async def get(self, user: None, opportunity_id: UUID) -> stored.Opportunity: ...


def eligibility_opportunity(record: stored.Opportunity, names: dict[UUID, str]) -> Opportunity:
    """The stored opportunity as the rules read it: the instant of the deadline for the rule,
    and its calendar day in UTC for the pages."""
    return Opportunity(
        id=str(record.id),
        title=record.title,
        description=record.description,
        institution=names.get(record.institution_id),
        status=record.status,
        deadline=record.deadline.date(),
        closes_at=record.deadline,
        requirements=[
            Requirement(
                id=str(r.id),
                rule_type=r.rule_type,
                threshold=r.threshold,
                must_have=r.must_have,
                weight=r.weight,
            )
            for r in record.requirements
        ],
    )


def _uuid(value: str | UUID) -> UUID | None:
    """The applications give a UUID, the search gives the text of the token."""
    if isinstance(value, UUID):
        return value
    try:
        return UUID(value)
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def eligibility_profile(user_id: UUID, education: list[Any], skills: list[Any]) -> Profile:
    """The two profile sections as the rules read them. An entry of another form is not used:
    the rules then say "cannot be checked", never a wrong "met"."""
    entries = [
        Education(
            degree_level=_text(e.get("degree_level")),
            field=_text(e.get("field")),
            grade=_number(e.get("grade")),
            grade_scale=_number(e.get("grade_scale")),
        )
        for e in education
        if isinstance(e, dict)
    ]
    return Profile(
        student_id=str(user_id),
        education=[e for e in entries if e.degree_level or e.field],
        skills=[s for s in map(_text, skills) if s],
    )


class SqlEligibilityStore:
    def __init__(self, database: Database, opportunities: OpenOpportunities) -> None:
        # The shared Database of the application (ADR-0003): a read joins an open transaction.
        self._database = database
        self._opportunities = opportunities

    async def open_opportunities(self) -> list[Opportunity]:
        records = await self._opportunities.list_open()
        if not records:
            return []
        names = await self._institution_names({r.institution_id for r in records})
        return [eligibility_opportunity(r, names) for r in records]

    async def opportunity(self, opportunity_id: str) -> Opportunity | None:
        """A published opportunity of any status; never a draft (a visitor's view of WBS-5.1)."""
        record_id = _uuid(opportunity_id)
        if record_id is None:
            return None
        try:
            record = await self._opportunities.get(None, record_id)
        except ApiError as err:
            if err.status == 404:
                return None
            raise
        names = await self._institution_names({record.institution_id})
        return eligibility_opportunity(record, names)

    async def profile(self, student_id: str | UUID) -> Profile | None:
        user_id = _uuid(student_id)
        if user_id is None:
            return None
        sections = await self._profile_sections(user_id)
        return None if sections is None else eligibility_profile(user_id, *sections)

    # --- The two SQL reads -------------------------------------------------------------------

    async def _institution_names(self, ids: set[UUID]) -> dict[UUID, str]:
        async with self._database.transaction():
            session = self._database.session()
            rows = await session.execute(INSTITUTION_NAMES, {"ids": list(ids)})
            return {row.id: row.name for row in rows}

    async def _profile_sections(self, user_id: UUID) -> tuple[list[Any], list[Any]] | None:
        async with self._database.transaction():
            session = self._database.session()
            row = (await session.execute(PROFILE, {"user_id": user_id})).first()
            return None if row is None else (row.education, row.skills)


class SqlHiddenOpportunities:
    """The "not interested" marks of the students in ``hidden_opportunities`` (#139).

    The port ``HiddenOpportunities`` of the eligibility service. An id that is not a UUID has
    no mark: a read gives nothing and a write changes nothing.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    async def marks(self, student_id: str) -> dict[str, datetime]:
        student = _uuid(student_id)
        if student is None:
            return {}
        async with self._database.transaction():
            rows = await self._database.session().execute(MARKS, {"student_id": student})
            return {str(row.opportunity_id): row.created_at for row in rows}

    async def hide(self, student_id: str, opportunity_id: str) -> None:
        await self._write(HIDE, student_id, opportunity_id)

    async def show(self, student_id: str, opportunity_id: str) -> None:
        await self._write(SHOW, student_id, opportunity_id)

    async def _write(self, statement: Any, student_id: str, opportunity_id: str) -> None:
        student, opportunity = _uuid(student_id), _uuid(opportunity_id)
        if student is None or opportunity is None:
            return
        async with self._database.transaction():
            await self._database.session().execute(
                statement, {"student_id": student, "opportunity_id": opportunity}
            )
