"""The AI search of the running application, built from the real parts (WBS-8.2).

Each part belongs to its module; this file only connects them:

- the feature switch and the credit parameters: ``SettingsReader`` over ``app_settings``
  (WBS-2.2). Only a stored ``true`` turns the search on.
- the monthly allowance: ``PostgresAllowance`` (WBS-11.1), through ``PostgresAISearch``.
- the CV summary: the reader of the profile runtime (WBS-3.1, WBS-4.2).
- the models: the LLM gateway and the embedding client of the AI foundation (WBS-14.5).
"""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.service import SettingsReader
from app.ai import build_embedding_client, build_llm_gateway
from app.ai_search.postgres import PostgresAISearch
from app.ai_search.ranking import Ranker
from app.credits.profile_runtime import AllowanceQueries, SettingsSnapshots
from app.credits.service import PostgresCredits
from app.eligibility.service import EligibilityService
from app.profiles.service import ProfileAccessDenied


class RuntimeCvSummaries:
    """``CvSummaries`` over the summary reader of the profile runtime.

    The runtime starts with the application and can be off (``app.state.profile_runtime`` is
    ``None``). Then no student has a summary, and the search answers ``no_cv_summary``.
    """

    def __init__(self, state: Any) -> None:
        self._state = state

    async def text(self, student_id: str) -> str | None:
        runtime = getattr(self._state, "profile_runtime", None)
        if runtime is None:
            return None
        try:
            UUID(student_id)
        except (ValueError, TypeError, AttributeError):
            return None
        try:
            return await runtime.summary_reader.text(student_id)
        except ProfileAccessDenied:
            # The account may have been suspended or erased since eligibility selection.
            return None


def build_ai_search(
    state: Any,
    sessions: async_sessionmaker[AsyncSession],
    eligibility: EligibilityService,
    *,
    ranker: Ranker | None = None,
) -> PostgresAISearch:
    """``state`` is ``app.state``. Tests give a ``ranker`` with scripted models."""
    settings = SettingsReader(SettingsSnapshots(sessions))
    queries = AllowanceQueries(sessions)
    credits = PostgresCredits(queries, settings)
    return PostgresAISearch(
        pool=queries,
        settings=credits.allowance_policy,
        credit_balance=credits.balance,
        eligibility=eligibility,
        summaries=RuntimeCvSummaries(state),
        switch=settings,
        ranker=ranker or Ranker(build_embedding_client(), build_llm_gateway()),
    )
