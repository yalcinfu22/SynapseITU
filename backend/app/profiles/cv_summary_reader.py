"""Read current CV summaries without exposing original CV contents."""

import json
from collections.abc import Callable
from uuid import UUID

from app.cv_summary.models import CvSummaryResult
from app.profiles.cv_consent import (
    CvConsentPolicy,
    require_consent_policy,
)
from app.profiles.cv_summary_repository import (
    SummaryTransactionFactory,
)
from app.profiles.service import ProfileAccessDenied


class CvSummaryReader:
    """Expose only the current, consent-compatible summary."""

    def __init__(
        self,
        *,
        transactions: SummaryTransactionFactory,
        consent_policy: CvConsentPolicy | None,
    ) -> None:
        self._transactions = transactions
        self._consent_policy = consent_policy

    async def get(
        self,
        user_id: UUID,
    ) -> CvSummaryResult | None:
        """Return the current summary or None when no CV exists."""

        policy = require_consent_policy(
            self._consent_policy,
        )

        async with self._transactions() as repository:
            return await repository.get_current(
                user_id,
                consent_version=policy.version,
            )

    async def text(
        self,
        student_id: str,
    ) -> str | None:
        """Implement app.ai_search.ports.CvSummaries.

        Missing and pending summaries are unavailable for ranking.

        Ready empty summaries remain distinguishable from missing
        summaries.

        The result contains only validated skills and interests.
        """

        user_id = UUID(student_id)

        result = await self.get(user_id)

        if result is None or result.summary is None:
            return None

        return json.dumps(
            result.summary.model_dump(),
            ensure_ascii=False,
            separators=(",", ":"),
        )


class RuntimeCvSummaries:
    """Private in-process consumer port; resolve the reader for each request.

    Do not cache personal summaries or expose a public arbitrary-student endpoint.
    The calling ranking service still owns its authorization and dispatch policy.
    """

    def __init__(self, resolve: Callable[[], CvSummaryReader | None]) -> None:
        self._resolve = resolve

    async def text(self, student_id: str) -> str | None:
        reader = self._resolve()
        if reader is None:
            return None
        try:
            UUID(student_id)
        except (ValueError, TypeError, AttributeError):
            return None
        try:
            return await reader.text(student_id)
        except ProfileAccessDenied:
            # A candidate may have been suspended or erased after selection.
            return None
