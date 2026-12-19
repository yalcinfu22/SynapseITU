"""Eligibility search (FR-35, FR-36) and the eligible pool for the AI search (FR-37)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.eligibility.models import Opportunity, Profile
from app.eligibility.rules import Evaluation, Verdict, evaluate
from app.text import best_matches, tokenize


class ProfileNotFound(LookupError):
    """The student has no profile. The routes answer 404 ``profile_not_found`` for this error
    only: any other lookup error (for example a ``KeyError`` of an adapter) is a fault."""


class Store(Protocol):
    """Data access. The database version comes with WBS-14.3."""

    async def open_opportunities(self) -> list[Opportunity]: ...

    async def profile(self, student_id: str) -> Profile | None: ...


class InMemoryStore:
    """For tests and local development until the database is ready."""

    def __init__(self, opportunities: list[Opportunity], profiles: list[Profile]) -> None:
        self._opportunities = opportunities
        self._profiles = {p.student_id: p for p in profiles}

    async def open_opportunities(self) -> list[Opportunity]:
        # Closed and archived opportunities are not in the eligibility search (FR-26).
        return [o for o in self._opportunities if o.status == "open"]

    async def profile(self, student_id: str) -> Profile | None:
        return self._profiles.get(student_id)


@dataclass(frozen=True)
class SearchResult:
    items: list[Evaluation]
    hint: str | None = None  # "relax_filters" when there is no result (FR-35)


class EligibilityService:
    def __init__(self, store: Store, today: Callable[[], date] = date.today) -> None:
        self._store = store
        self._today = today

    async def _profile(self, student_id: str) -> Profile:
        profile = await self._store.profile(student_id)
        if profile is None:
            raise ProfileNotFound(f"no profile for student {student_id}")
        return profile

    async def search(
        self,
        student_id: str,
        query: str = "",
        filters: dict[str, str] | None = None,
        eligible_only: bool = False,
    ) -> SearchResult:
        profile = await self._profile(student_id)
        opportunities = await self._store.open_opportunities()

        institution = (filters or {}).get("institution")
        if institution:
            opportunities = [o for o in opportunities if o.institution == institution]

        if tokenize(query):
            opportunities = best_matches(query, opportunities, Opportunity.search_text)

        today = self._today()
        items = [evaluate(o, profile, today) for o in opportunities]
        if eligible_only:
            items = [e for e in items if e.verdict is Verdict.ELIGIBLE]
        return SearchResult(items, None if items else "relax_filters")

    async def eligible_pool(self, student_id: str) -> list[Evaluation]:
        """The one interface for the AI search (FR-37).

        Only eligible opportunities. Each evaluation has the opportunity and the
        missing plus requirements, with their status (not met or cannot be checked).
        """
        profile = await self._profile(student_id)
        today = self._today()
        evaluations = [evaluate(o, profile, today) for o in await self._store.open_opportunities()]
        return [e for e in evaluations if e.verdict is Verdict.ELIGIBLE]
