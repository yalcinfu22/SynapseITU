"""Durable CV summary processing and persistence contracts."""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.cv_summary.models import CvSummaryResult, MatchingAnswer

# Initial background attempt plus at most three background retries.
MAX_SUMMARY_ATTEMPTS = 4


@dataclass(frozen=True, slots=True)
class SummaryClaim:
    """A document-specific, time-limited processing claim."""

    document_id: UUID
    user_id: UUID
    storage_key: UUID
    consent_version: str
    token: UUID
    attempt_count: int
    lease_until: datetime
    # The name of the account. The worker removes it from the text for the model and checks
    # that the answer does not have it. It is never sent and never stored with the summary.
    account_name: str = ""


class CvSummaryRepository(Protocol):
    """Summary persistence within caller-managed transactions."""

    async def get_current(
        self,
        user_id: UUID,
        *,
        consent_version: str,
    ) -> CvSummaryResult | None:
        """Return the current document's summary state.

        Recheck the authoritative student account.

        A document recorded under an obsolete consent policy must
        not expose its summary to current downstream consumers.
        """
        ...

    async def claim_next(
        self,
        *,
        consent_version: str,
        lease_duration: timedelta,
    ) -> SummaryClaim | None:
        """Claim one eligible pending summary.

        Increment the durable attempt count and assign a fresh token.

        Concurrent workers must not claim the same available job.
        Expired claims may be replaced if attempts remain.
        """
        ...

    async def is_current(
        self,
        claim: SummaryClaim,
    ) -> bool:
        """Check current document, account, consent and lease identity."""
        ...

    async def authorize_dispatch(self, claim: SummaryClaim) -> bool:
        """Admit a live claim under the student and summary row locks.

        Admission is ordered with lifecycle changes by the row locks and
        requires a successful transaction commit.
        It is not a durable in-flight receipt or a guarantee of provider erasure.
        Do not retain the transaction while performing network I/O.
        """
        ...

    async def record_dispatch(self, claim: SummaryClaim, dispatch_id: UUID) -> bool:
        """Authorize and record one attempt in the same short transaction."""
        ...

    async def settle_dispatch(self, claim: SummaryClaim, dispatch_id: UUID) -> bool:
        """Remove only the matching receipt after known backend completion.

        This must work after document or account deletion. No lease timeout
        or metadata cascade may settle an uncertain receipt.
        """
        ...

    async def release_unused_claim(
        self,
        claim: SummaryClaim,
        *,
        retry_delay: timedelta,
    ) -> bool:
        """Refund a current claim interrupted before generation.

        The caller must know that generation has not started. A release
        is conditional on the original live claim and eligible account.
        Crashed, expired or superseded claims must not be refunded.
        """
        ...

    async def finish(
        self,
        claim: SummaryClaim,
        result: CvSummaryResult,
        *,
        retry_delay: timedelta,
    ) -> bool:
        """Persist a result only for the matching current claim.

        A pending result schedules a later attempt when the retry
        budget allows it. Unsupported evidence has no future retry.
        Exhausted is a read-only state derived from the attempt budget.

        A stale, deleted, expired or superseded claim returns False.
        Never recreate deleted metadata or summaries.
        """
        ...


SummaryTransactionFactory = Callable[
    [],
    AbstractAsyncContextManager[CvSummaryRepository],
]


class CvSummaryGenerator(Protocol):
    """Trusted application adapter; unknown recipient configurations fail closed."""

    def allows_cv_processing(self, *, external_services: tuple[str, ...]) -> bool:
        """Return whether the actual configured processing path is authorized."""
        ...

    async def generate(
        self,
        cv_text: str,
        *,
        before_attempt: Callable[[], Awaitable[bool]],
        after_attempt: Callable[[], Awaitable[None]],
    ) -> CvSummaryResult: ...

    async def generate_matching(
        self,
        cv_text: str,
        *,
        before_attempt: Callable[[], Awaitable[bool]],
        after_attempt: Callable[[], Awaitable[None]],
    ) -> MatchingAnswer | None:
        """The paragraph and the inferred interests, before the checks of the worker.

        ``None``: the call failed. The worker calls this after the call for the lists, or
        alone when the student's own CV has no supported list, with the text of
        ``prepare_matching_text``. A denied document gets no call. A generator without this
        call gives the lists alone.
        """
        ...
