"""Read current CV summaries without exposing original CV contents."""

import json
from uuid import UUID

from app.cv_summary.models import CvSummary, CvSummaryResult
from app.profiles.cv_consent import (
    CvConsentPolicy,
    require_consent_policy,
)
from app.profiles.cv_summary_matching import is_safe_paragraph
from app.profiles.cv_summary_repository import (
    SummaryTransactionFactory,
)


def _checked(result: CvSummaryResult | None) -> CvSummaryResult | None:
    """The result without a stored paragraph that does not pass the checks of today."""
    summary = result.summary if result is not None else None
    if summary is None or summary.highlights is None or is_safe_paragraph(summary.highlights):
        return result
    rest = summary.model_copy(update={"highlights": None})
    if not (rest.skills or rest.interests or rest.inferred_interests):
        return CvSummaryResult(status="unsupported")  # nothing is left to show or to match
    return CvSummaryResult(status="ready", summary=rest)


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
            result = await repository.get_current(
                user_id,
                consent_version=policy.version,
            )
        return _checked(result)

    async def text(
        self,
        student_id: str,
    ) -> str | None:
        """Implement app.ai_search.ports.CvSummaries.

        Missing, pending, unsupported and exhausted summaries are unavailable for ranking.

        Ready empty summaries remain distinguishable from missing
        summaries.

        The result has the validated skills and interests and nothing more, so it can go to
        any approved recipient. The paragraph and the inferred interests are only in
        ``local_text``. A summary that has only those two gives None here.
        """

        summary = await self._summary(student_id)
        if summary is None:
            return None
        lists = CvSummary(skills=summary.skills, interests=summary.interests)
        if lists != summary and not (lists.skills or lists.interests):
            return None
        return _json(lists)

    async def local_text(self, student_id: str) -> str | None:
        """The whole summary, with the paragraph and the inferred interests.

        Only for a model on this machine (``app.ai.recipient``): the paragraph is free text
        from the CV, and the consent of the student names no external recipient for it.
        """
        summary = await self._summary(student_id)
        return None if summary is None else _json(summary)

    async def _summary(self, student_id: str) -> CvSummary | None:
        result = await self.get(UUID(student_id))
        return None if result is None else result.summary


def _json(summary: CvSummary) -> str:
    return json.dumps(
        summary.model_dump(exclude_defaults=True), ensure_ascii=False, separators=(",", ":")
    )
