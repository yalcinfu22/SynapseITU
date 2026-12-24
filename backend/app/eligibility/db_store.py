"""The eligibility store over PostgreSQL (WBS-7.1, #46; ADR-0003).

One adapter for the port ``Store`` of the eligibility service:

- The open opportunities come through ``OpportunityService.list_open()`` of WBS-5.1, so this
  module reads no opportunity table. It adds the institution name, which the search filter and
  the result need.
- The profile comes from the table ``student_profiles`` (WBS-14.3, #256). The profile module
  (WBS-3.1) writes it; this module only reads the sections that the rules use: education,
  skills and languages, and the working time for the search.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import text

from app.db import Database
from app.eligibility.models import Education, Language, Opportunity, Profile, Requirement
from app.errors import ApiError
from app.opportunities import models as stored

INSTITUTION_NAMES = text("SELECT id, name FROM institutions WHERE id = ANY(:ids)")
INSTITUTION_KINDS = text(
    "SELECT id, kind FROM institutions WHERE id = ANY(:ids) AND kind IS NOT NULL"
)
PROFILE = text(
    "SELECT education, skills, preferences->>'work_time' AS work_time, languages "
    "FROM student_profiles WHERE user_id = :user_id"
)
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


def eligibility_opportunity(
    record: stored.Opportunity, names: dict[UUID, str], kinds: dict[UUID, str] | None = None
) -> Opportunity:
    """The stored opportunity as the rules read it: the instant of the deadline for the rule,
    and its calendar day in UTC for the pages. ``kinds``: the institution types, for the
    filter."""
    return Opportunity(
        id=str(record.id),
        title=record.title,
        description=record.description,
        institution=names.get(record.institution_id),
        status=record.status,
        deadline=record.deadline.date(),
        closes_at=record.deadline,
        work_time=record.work_time,
        location_type=record.location_type,
        city=record.city,
        tags=list(record.tags),
        institution_kind=(kinds or {}).get(record.institution_id),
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


def eligibility_profile(
    user_id: UUID,
    education: list[Any],
    skills: list[Any],
    work_time: Any = None,
    languages: Sequence[Any] = (),
) -> Profile:
    """The profile sections as the rules read them, in the order of ``_profile_sections``. An
    entry of another form is not used: the rules then say "cannot be checked", never a wrong
    "met". ``work_time``: the working time of the preferences, which the search returns."""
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
        languages=[
            Language(code=code, level=level)
            for e in languages
            if isinstance(e, dict)
            and (code := _text(e.get("code")))
            and (level := _text(e.get("level")))
        ],
        work_time=_text(work_time),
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
        ids = {r.institution_id for r in records}
        names, kinds = await self._institution_names(ids), await self._institution_kinds(ids)
        return [eligibility_opportunity(r, names, kinds) for r in records]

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
        ids = {record.institution_id}
        names, kinds = await self._institution_names(ids), await self._institution_kinds(ids)
        return eligibility_opportunity(record, names, kinds)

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

    async def _institution_kinds(self, ids: set[UUID]) -> dict[UUID, str]:
        async with self._database.transaction():
            session = self._database.session()
            rows = await session.execute(INSTITUTION_KINDS, {"ids": list(ids)})
            return {row.id: row.kind for row in rows}

    async def _profile_sections(self, user_id: UUID) -> tuple[Any, ...] | None:
        async with self._database.transaction():
            session = self._database.session()
            row = (await session.execute(PROFILE, {"user_id": user_id})).first()
            if row is None:
                return None
            return row.education, row.skills, row.work_time, row.languages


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
