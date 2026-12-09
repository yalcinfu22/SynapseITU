"""Independent Discovery orchestration (WBS-8.3, FR-40–42, UC-08)."""

from collections.abc import Sequence

from app.discovery.models import (
    DEFAULT_LIMIT,
    DiscoveryIn,
    DiscoveryOut,
)
from app.discovery.ports import (
    CvSummaries,
    FeatureSwitch,
    Opportunities,
    ProfileInterests,
)
from app.discovery.privacy import prepare_terms
from app.discovery.ranking import (
    FEATURE,
    DiscoveryEmbedder,
    rank_discovery,
)


class DiscoveryService:
    """Match opportunities independently of eligibility and AI ranking."""

    def __init__(
        self,
        *,
        summaries: CvSummaries,
        profiles: ProfileInterests,
        opportunities: Opportunities,
        switch: FeatureSwitch,
        embedder: DiscoveryEmbedder | None,
    ) -> None:
        self.summaries = summaries
        self.profiles = profiles
        self.opportunities = opportunities
        self.switch = switch
        self.embedder = embedder

    async def _is_enabled(self) -> bool:
        """Read the current feature switch without caching its value."""
        enabled = await self.switch.is_on(FEATURE)

        if type(enabled) is not bool:
            raise ValueError("Invalid Discovery feature-switch value.")

        return enabled

    async def search(
        self,
        student_id: str,
        *,
        limit: int = DEFAULT_LIMIT,
    ) -> DiscoveryOut:
        """Match published opportunities using a ready CV summary."""
        request = DiscoveryIn(limit=limit)

        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")

        summary = await self.summaries.ready(student_id)

        if summary is None:
            return DiscoveryOut(outcome="no_cv_summary")

        terms = prepare_terms(summary.skills + summary.interests)

        if not terms:
            return DiscoveryOut(
                outcome="empty",
                mode="full_text",
            )

        return await self._rank(
            terms,
            limit=request.limit,
        )

    async def discover_interests(
        self,
        student_id: str,
    ) -> DiscoveryOut:
        """Match stored interests independently of eligibility.

        Explicit profile interests take precedence. Ready CV-summary
        interests are used only when profile interests are absent.
        """
        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")

        terms = prepare_terms(await self.profiles.interests(student_id))

        if not terms:
            summary = await self.summaries.ready(student_id)

            if summary is None:
                return DiscoveryOut(outcome="no_interests")

            terms = prepare_terms(summary.interests)

        if not terms:
            return DiscoveryOut(outcome="no_interests")

        return await self._rank(
            terms,
            limit=DEFAULT_LIMIT,
        )

    async def _rank(
        self,
        terms: Sequence[str],
        *,
        limit: int,
    ) -> DiscoveryOut:
        """Retrieve candidates and rank them with fresh switch checks."""
        candidates = await self.opportunities.list_candidates()

        # The switch may have changed during data retrieval.
        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")

        result = await rank_discovery(
            terms,
            candidates,
            embedder=self.embedder,
            limit=limit,
        )

        # Do not return a result when the feature became disabled
        # while ranking was in progress.
        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")

        return result
