"""Read current CV summaries without exposing original CV contents."""

import json
from uuid import UUID

from app.cv_summary.models import CvSummaryResult
from app.profiles.cv_consent import (
    CvConsentPolicy,
    require_consent_policy,
)
from app.profiles.cv_summary_repository import (
    SummaryTransactionFactory,
)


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

        Missing, pending, unsupported and exhausted summaries are unavailable for ranking.

        Ready empty summaries remain distinguishable from missing
        summaries.

        The result contains the validated skills and interests and, when the summary has
        them, the checked paragraph and the inferred interests. A summary without the two
        gives the same text as before they existed.
        """

        user_id = UUID(student_id)

        result = await self.get(user_id)

        if result is None or result.summary is None:
            return None

        return json.dumps(
            result.summary.model_dump(exclude_defaults=True),
            ensure_ascii=False,
            separators=(",", ":"),
        )
