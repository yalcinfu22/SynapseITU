"""The candidate ranking in the running application (WBS-8.4, UC-11).

The adapters of the ports read through the modules that own the data, and never write:

- the opportunity and its requirements: ``SqlOpportunityRepository`` (WBS-5.1);
- the open applications: ``SqlApplicationRepository`` (WBS-6.1);
- the CV summaries: the summary reader of the profile runtime (WBS-4.2), as the AI search;
- the switch ``candidate_ranking``: ``SettingsReader`` over ``app_settings`` (WBS-2.2).

The model is the one of ``LLM_*``. The CV summaries may go only to an approved local model
(WBS-4.2): the same exact addresses as CV Adaptor (``private_model_urls``) and no API key,
checked when the app starts and again before each request, retries included. With another
address the service is not built and the endpoint answers 503 ``not_configured``.
``CANDIDATE_RANKING_LLM_TIMEOUT_SECONDS`` can give the ranking a longer time limit than the
other features, because one ranking call reads up to five CV summaries.
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import replace
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.service import SettingsReader
from app.ai.config import AISettings
from app.ai.llm import LLMGateway
from app.ai_search.runtime import RuntimeCvSummaries
from app.applications.db_repository import SqlApplicationRepository
from app.candidate_ranking.ports import Applicant, OpportunityForRanking
from app.candidate_ranking.service import CandidateRankingService
from app.credits.profile_runtime import SettingsSnapshots
from app.cv_summary.local_backend import LocalCvChatBackend
from app.db import Database
from app.eligibility.models import Requirement
from app.opportunities.db_repository import SqlOpportunityRepository

OPEN_STATUSES = ("submitted", "under_review")
TIMEOUT_ENV = "CANDIDATE_RANKING_LLM_TIMEOUT_SECONDS"
MAX_TIMEOUT_S = 140  # below the 150 s limit of the browser request
logger = logging.getLogger(__name__)


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except (ValueError, TypeError, AttributeError):
        return None


class SqlRankingOpportunities:
    """``OpportunityReader``: the opportunity with its owner and requirements."""

    def __init__(self, database: Database) -> None:
        self._database = database
        self._repository = SqlOpportunityRepository(database)

    async def opportunity(self, opportunity_id: str) -> OpportunityForRanking | None:
        key = _uuid(opportunity_id)
        if key is None:
            return None
        async with self._database.transaction():
            record = await self._repository.get(key)
        if record is None:
            return None
        return OpportunityForRanking(
            id=str(record.id),
            owner_id=str(record.owner_id) if record.owner_id is not None else None,
            title=record.title,
            description=record.description,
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


class SqlRankingApplications:
    """``Applications``: the submitted and under-review applications, oldest first."""

    def __init__(self, database: Database) -> None:
        self._database = database
        self._repository = SqlApplicationRepository(database)

    async def open_applications(self, opportunity_id: str) -> list[Applicant]:
        key = _uuid(opportunity_id)
        if key is None:
            return []
        async with self._database.transaction():
            records = await self._repository.list_by_opportunity(key)
        # The repository gives the newest first; equal scores keep the order of the applications.
        return [
            Applicant(application_id=str(a.id), student_id=str(a.student_id))
            for a in reversed(records)
            if a.status in OPEN_STATUSES
        ]


def ranking_settings(env: Mapping[str, str] | None = None) -> AISettings:
    """``LLM_*``, with the time limit of ``CANDIDATE_RANKING_LLM_TIMEOUT_SECONDS`` if it is set."""
    env = os.environ if env is None else env
    settings = AISettings.from_env(env)
    value = env.get(TIMEOUT_ENV, "").strip()
    if not value:
        return settings
    timeout = float(value)
    if not 0 < timeout <= MAX_TIMEOUT_S:
        raise ValueError(f"{TIMEOUT_ENV} must be more than 0 and at most {MAX_TIMEOUT_S}.")
    return replace(settings, llm_timeout_s=timeout)


def build_candidate_ranking(
    state: Any,
    database: Database,
    sessions: async_sessionmaker[AsyncSession],
    *,
    settings: AISettings | None = None,
) -> CandidateRankingService | None:
    """``state`` is ``app.state``: the profile runtime starts with the application. None when
    the model is not an approved local one."""
    s = settings or ranking_settings()
    # The local CV backend checks the address again before every request (gateway retries too).
    backend = LocalCvChatBackend(s)
    if not backend.recipient_is_local():
        logger.warning(
            "candidate_ranking is off: LLM_BASE_URL is not an approved local model address"
        )
        return None
    return CandidateRankingService(
        gateway=LLMGateway(backend, timeout_s=s.llm_timeout_s, max_retries=s.llm_max_retries),
        opportunities=SqlRankingOpportunities(database),
        applications=SqlRankingApplications(database),
        summaries=RuntimeCvSummaries(state),
        switch=SettingsReader(SettingsSnapshots(sessions)),
    )
