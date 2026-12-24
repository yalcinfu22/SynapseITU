"""Eligibility search (FR-35, FR-36) and the eligible pool for the AI search (FR-37)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Protocol

from app.eligibility.models import Opportunity, Profile
from app.eligibility.rules import Evaluation, Verdict, clocks, evaluate
from app.text import best_matches, fold, tokenize


class ProfileNotFound(LookupError):
    """The student has no profile. The routes answer 404 ``profile_not_found`` for this error
    only: any other lookup error (for example a ``KeyError`` of an adapter) is a fault."""


class MarksNotConfigured(RuntimeError):
    """The service has no store for the "not interested" marks (no database)."""


class OpportunityNotFound(LookupError):
    """No opportunity with this id that a student can see."""


class Store(Protocol):
    """Data access. The database version comes with WBS-14.3."""

    async def open_opportunities(self) -> list[Opportunity]: ...

    async def opportunity(self, opportunity_id: str) -> Opportunity | None:
        """One published opportunity (open, closed or archived), or None."""
        ...

    async def profile(self, student_id: str) -> Profile | None: ...


class InMemoryStore:
    """For tests and local development until the database is ready."""

    def __init__(self, opportunities: list[Opportunity], profiles: list[Profile]) -> None:
        self._opportunities = opportunities
        self._profiles = {p.student_id: p for p in profiles}

    async def open_opportunities(self) -> list[Opportunity]:
        # Closed and archived opportunities are not in the eligibility search (FR-26).
        return [o for o in self._opportunities if o.status == "open"]

    async def opportunity(self, opportunity_id: str) -> Opportunity | None:
        # A draft is visible to its owner only.
        found = [o for o in self._opportunities if o.id == opportunity_id and o.status != "draft"]
        return found[0] if found else None

    async def profile(self, student_id: str) -> Profile | None:
        return self._profiles.get(student_id)


class HiddenOpportunities(Protocol):
    """The "not interested" marks of the students (issue #139).

    A mark is personal data of the student: no owner and no AI provider reads it. The
    database version is the table ``hidden_opportunities``.
    """

    async def marks(self, student_id: str) -> dict[str, datetime]:
        """Opportunity id and the time of the mark, for one student."""
        ...

    async def hide(self, student_id: str, opportunity_id: str) -> None:
        """A second call for the same pair changes nothing."""
        ...

    async def show(self, student_id: str, opportunity_id: str) -> None:
        """No error when there is no mark."""
        ...


class InMemoryHiddenOpportunities:
    """For tests and local development until the database is ready."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._now = now
        self._marks: dict[str, dict[str, datetime]] = {}

    async def marks(self, student_id: str) -> dict[str, datetime]:
        return dict(self._marks.get(student_id, {}))

    async def hide(self, student_id: str, opportunity_id: str) -> None:
        self._marks.setdefault(student_id, {}).setdefault(opportunity_id, self._now())

    async def show(self, student_id: str, opportunity_id: str) -> None:
        self._marks.get(student_id, {}).pop(opportunity_id, None)


@dataclass(frozen=True)
class SearchResult:
    items: list[Evaluation]
    hint: str | None = None  # "relax_filters" when there is no result (FR-35)
    hidden_ids: set[str] = field(default_factory=set)  # items that the student hid
    work_time: str | None = None  # the working time of the profile preferences


@dataclass(frozen=True)
class HiddenItem:
    opportunity: Opportunity
    hidden_at: datetime


def _name_key(name: str | None) -> str:
    """A name as the institution filter compares it: a part of the name is found in any case,
    with or without the Turkish letters, and with any spaces.

    ``fold`` is the normalization of the keyword search: I, İ and ı become i (a plain
    ``lower`` or ``casefold`` keeps them apart), and ğ, ü, ş, ö, ç lose their marks.
    """
    return " ".join(fold(name or "").split())


# Filters that compare a value exactly; each is named like the field of the opportunity.
EXACT_FILTERS = ("work_time", "location_type", "institution_kind")


def _filtered(opportunities: list[Opportunity], filters: dict[str, str]) -> list[Opportunity]:
    """The opportunities that match every filter that is given; an empty text is no filter.

    The institution, the city and the topic are found by a part of the text, in any case and
    with or without the Turkish letters (``_name_key``). A flexible opportunity matches a
    full-time or a part-time filter too: the student can do it either way. An opportunity
    without the detail does not match a filter on it.
    """
    found = opportunities
    institution = _name_key(filters.get("institution"))
    if institution:
        found = [o for o in found if institution in _name_key(o.institution)]
    city = _name_key(filters.get("city"))
    if city:
        found = [o for o in found if city in _name_key(o.city)]
    tag = _name_key(filters.get("tag"))
    if tag:
        found = [o for o in found if any(tag in _name_key(t) for t in o.tags)]
    for name in EXACT_FILTERS:
        wanted = filters.get(name)
        if not wanted:
            continue
        accepted = {wanted, "flexible"} if name == "work_time" else {wanted}
        found = [o for o in found if getattr(o, name) in accepted]
    return found


class EligibilityService:
    def __init__(
        self,
        store: Store,
        today: Callable[[], date] | None = None,
        hidden: HiddenOpportunities | None = None,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._now, self._today = clocks(today, now)
        self._hidden = hidden

    async def _profile(self, student_id: str) -> Profile:
        profile = await self._store.profile(student_id)
        if profile is None:
            raise ProfileNotFound(f"no profile for student {student_id}")
        return profile

    async def _marks(self, student_id: str) -> dict[str, datetime]:
        return await self._hidden.marks(student_id) if self._hidden else {}

    async def search(
        self,
        student_id: str,
        query: str = "",
        filters: dict[str, str] | None = None,
        eligible_only: bool = False,
        include_hidden: bool = False,
    ) -> SearchResult:
        profile = await self._profile(student_id)
        opportunities = await self._store.open_opportunities()

        marks = await self._marks(student_id)
        if not include_hidden:
            opportunities = [o for o in opportunities if o.id not in marks]

        opportunities = _filtered(opportunities, filters or {})

        if tokenize(query):
            opportunities = best_matches(query, opportunities, Opportunity.search_text)

        today, now = self._today(), self._now and self._now()
        items = [evaluate(o, profile, today, now) for o in opportunities]
        if eligible_only:
            items = [e for e in items if e.verdict is Verdict.ELIGIBLE]
        hidden_ids = {e.opportunity.id for e in items if e.opportunity.id in marks}
        return SearchResult(
            items, None if items else "relax_filters", hidden_ids, profile.work_time
        )

    async def eligible_pool(self, student_id: str) -> list[Evaluation]:
        """The one interface for the AI search (FR-37).

        Only eligible opportunities that the student did not hide. Each evaluation has the
        opportunity and the missing plus requirements, with their status (not met or cannot
        be checked).
        """
        marks = await self._marks(student_id)
        return [e for e in await self._eligible(student_id) if e.opportunity.id not in marks]

    async def hidden_eligible_count(self, student_id: str) -> int:
        """How many eligible opportunities the student hid. For the empty AI search result."""
        marks = await self._marks(student_id)
        if not marks:
            return 0
        return sum(e.opportunity.id in marks for e in await self._eligible(student_id))

    async def _eligible(self, student_id: str) -> list[Evaluation]:
        profile = await self._profile(student_id)
        today, now = self._today(), self._now and self._now()
        evaluations = [
            evaluate(o, profile, today, now) for o in await self._store.open_opportunities()
        ]
        return [e for e in evaluations if e.verdict is Verdict.ELIGIBLE]

    async def hide(self, student_id: str, opportunity_id: str) -> None:
        if self._hidden is None:
            raise MarksNotConfigured("no store for the hidden opportunities")
        if await self._store.opportunity(opportunity_id) is None:
            raise OpportunityNotFound(opportunity_id)
        await self._hidden.hide(student_id, opportunity_id)

    async def show(self, student_id: str, opportunity_id: str) -> None:
        if self._hidden is None:
            raise MarksNotConfigured("no store for the hidden opportunities")
        await self._hidden.show(student_id, opportunity_id)

    async def hidden_list(self, student_id: str) -> list[HiddenItem]:
        """The marks of the student, newest first. A closed opportunity stays in the list."""
        items = []
        for opportunity_id, hidden_at in (await self._marks(student_id)).items():
            opportunity = await self._store.opportunity(opportunity_id)
            if opportunity is not None:
                items.append(HiddenItem(opportunity, hidden_at))
        return sorted(items, key=lambda i: i.hidden_at, reverse=True)
