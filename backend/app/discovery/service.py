"""Independent Discovery orchestration (WBS-8.3, FR-40–42, UC-08)."""

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Literal, Protocol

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
    DiscoveryDispatchUnavailable,
    DiscoveryEmbedder,
    rank_discovery,
)
from app.discovery.recipient import require_local_recipient

MAX_CONCURRENT_SEARCHES = 4
POLICY_TIMEOUT_S = 2.0
Source = Literal["cv_summary", "profile_interests"]
SourceSnapshot = tuple[Source, tuple[str, ...]]


class DiscoveryProcessingDenied(RuntimeError):
    """Current processing authorization cannot be established."""


class DiscoveryProcessingPolicy(Protocol):
    """Trusted application policy, not a consent record or transport proof.

    With terms=None, verify permission to read the current owner-scoped source.
    With terms supplied, also verify the exact prepared values against the
    currently authorized source. Empty terms are meaningful for fallback.
    A production adapter must enforce current account/consent/source revision
    and permitted values. Recipient checks must bind the actual embedder
    configuration, including fallback and usage destinations.
    """

    async def allows_source(
        self, student_id: str, *, source: Source, terms: tuple[str, ...] | None
    ) -> bool: ...

    async def allows_embedding(
        self,
        student_id: str,
        *,
        source: Source,
        terms: tuple[str, ...],
        embedder: DiscoveryEmbedder,
    ) -> bool: ...


class DiscoveryInvalidSwitch(ValueError):
    """The feature-switch adapter returned an invalid decision."""


class DiscoveryCapacityExceeded(RuntimeError):
    """The standalone service has no free request slot."""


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
        processing_policy: DiscoveryProcessingPolicy | None = None,
    ) -> None:
        self.summaries = summaries
        self.profiles = profiles
        self.opportunities = opportunities
        self.switch = switch
        self.embedder = embedder
        self.processing_policy = processing_policy
        self._active_searches = 0

    @contextmanager
    def _admission(self) -> Iterator[None]:
        """Bound concurrent work per instance on its owning event loop.

        No await occurs between checking and acquiring a slot. Reject
        excess work rather than maintaining an unbounded waiting queue.
        """
        if self._active_searches >= MAX_CONCURRENT_SEARCHES:
            raise DiscoveryCapacityExceeded("Discovery capacity exhausted.")

        self._active_searches += 1
        try:
            yield
        finally:
            self._active_searches -= 1

    async def _require_policy_decision(
        self, check: Callable[[DiscoveryProcessingPolicy], Awaitable[bool]]
    ) -> None:
        policy = self.processing_policy
        if policy is None:
            raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")

        try:
            async with asyncio.timeout(POLICY_TIMEOUT_S):
                allowed = await check(policy)
        except Exception:
            # Policy failures are not provider failures and may contain
            # private adapter details. Cancellation must still propagate.
            raise DiscoveryProcessingDenied(
                "Discovery processing authorization unavailable."
            ) from None

        if allowed is not True or self.processing_policy is not policy:
            raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")

    async def _require_source(
        self,
        student_id: str,
        source: Source,
        terms: tuple[str, ...] | None = None,
    ) -> None:
        await self._require_policy_decision(
            lambda policy: policy.allows_source(student_id, source=source, terms=terms)
        )

    async def _require_current_sources(
        self,
        student_id: str,
        snapshots: tuple[SourceSnapshot, ...],
    ) -> None:
        for source, terms in snapshots:
            await self._require_source(student_id, source)
            await self._require_source(student_id, source, terms)

    async def _require_embedding(
        self,
        student_id: str,
        source: Source,
        terms: tuple[str, ...],
        embedder: DiscoveryEmbedder,
    ) -> None:
        if self.embedder is not embedder:
            raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")
        await self._require_policy_decision(
            lambda policy: policy.allows_embedding(
                student_id,
                source=source,
                terms=terms,
                embedder=embedder,
            )
        )
        if self.embedder is not embedder:
            raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")
        require_local_recipient(embedder)

    async def _is_enabled(self) -> bool:
        """Read the current feature switch without caching its value."""
        try:
            async with asyncio.timeout(POLICY_TIMEOUT_S):
                enabled = await self.switch.is_on(FEATURE)
        except Exception as err:
            raise DiscoveryDispatchUnavailable(
                "Discovery dispatch authorization unavailable."
            ) from err

        if type(enabled) is not bool:
            raise DiscoveryInvalidSwitch("Invalid Discovery feature-switch value.")

        return enabled

    async def available(self) -> bool:
        """Check the current switch without reading any personal data."""
        return await self._is_enabled()

    async def search(
        self,
        student_id: str,
        *,
        limit: int = DEFAULT_LIMIT,
    ) -> DiscoveryOut:
        """Match published opportunities using a ready CV summary."""
        with self._admission():
            return await self._search(student_id, limit=limit)

    async def _search(self, student_id: str, *, limit: int) -> DiscoveryOut:
        request = DiscoveryIn(limit=limit)

        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")

        await self._require_source(student_id, "cv_summary")
        summary = await self.summaries.ready(student_id)

        if summary is None:
            await self._require_source(student_id, "cv_summary")
            return DiscoveryOut(outcome="no_cv_summary")

        terms = prepare_terms(summary.skills + summary.interests)
        await self._require_source(student_id, "cv_summary", terms)
        snapshots: tuple[SourceSnapshot, ...] = (("cv_summary", terms),)

        if not terms:
            await self._require_current_sources(student_id, snapshots)
            return DiscoveryOut(
                outcome="empty",
                mode="full_text",
            )

        return await self._rank(student_id, snapshots, limit=request.limit)

    async def discover_interests(
        self,
        student_id: str,
    ) -> DiscoveryOut:
        """Match stored interests independently of eligibility.

        Explicit profile interests take precedence. Ready CV-summary
        interests are used only when profile interests are absent.
        """
        with self._admission():
            return await self._discover_interests(student_id)

    async def _discover_interests(self, student_id: str) -> DiscoveryOut:
        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")

        await self._require_source(student_id, "profile_interests")
        terms = prepare_terms(await self.profiles.interests(student_id))
        await self._require_source(student_id, "profile_interests", terms)
        snapshots: tuple[SourceSnapshot, ...] = (("profile_interests", terms),)

        if not terms:
            # A denied profile read cannot authorize CV fallback. Bind
            # the observed empty profile to subsequent freshness checks.
            await self._require_current_sources(student_id, snapshots)
            await self._require_source(student_id, "cv_summary")
            summary = await self.summaries.ready(student_id)

            if summary is None:
                await self._require_current_sources(student_id, snapshots)
                await self._require_source(student_id, "cv_summary")
                return DiscoveryOut(outcome="no_interests")

            terms = prepare_terms(summary.interests)
            await self._require_source(student_id, "cv_summary", terms)
            snapshots += (("cv_summary", terms),)

        if not terms:
            await self._require_current_sources(student_id, snapshots)
            return DiscoveryOut(outcome="no_interests")

        return await self._rank(student_id, snapshots, limit=DEFAULT_LIMIT)

    async def _rank(
        self,
        student_id: str,
        snapshots: tuple[SourceSnapshot, ...],
        *,
        limit: int,
    ) -> DiscoveryOut:
        """Rank one authorized source snapshot with fresh admission checks."""
        source, terms = snapshots[-1]
        await self._require_current_sources(student_id, snapshots)
        candidates = await self.opportunities.list_candidates()

        # The switch and the source may have changed during data retrieval.
        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")
        await self._require_current_sources(student_id, snapshots)

        embedder = self.embedder
        semantic_admitted = False

        async def authorize_dispatch() -> bool:
            nonlocal semantic_admitted
            await self._require_current_sources(student_id, snapshots)
            if embedder is None:
                raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")
            await self._require_embedding(student_id, source, terms, embedder)
            # Read the switch after the policy awaits and reject a changed
            # configured embedder rather than authorizing another object.
            enabled = await self._is_enabled()
            if self.embedder is not embedder:
                raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")
            if enabled:
                require_local_recipient(embedder)
                semantic_admitted = True
            return enabled

        result = await rank_discovery(
            terms,
            candidates,
            embedder=embedder,
            limit=limit,
            before_dispatch=authorize_dispatch,
            before_fallback=authorize_dispatch,
        )

        # A denial observed during dispatch remains authoritative
        # for this request, even if the feature is re-enabled later.
        if result.outcome == "switch_off":
            return result

        # Do not return a result when the feature became disabled
        # while ranking was in progress.
        await self._require_current_sources(student_id, snapshots)
        if semantic_admitted and embedder is not None:
            await self._require_embedding(student_id, source, terms, embedder)
        if not await self._is_enabled():
            return DiscoveryOut(outcome="switch_off")
        if semantic_admitted:
            if self.embedder is not embedder:
                raise DiscoveryProcessingDenied("Discovery processing authorization unavailable.")
            require_local_recipient(embedder)
        return result
