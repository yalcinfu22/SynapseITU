"""The AI search of the running application, built from the real parts (WBS-8.2).

Each part belongs to its module; this file only connects them:

- the feature switch and the credit parameters: ``SettingsReader`` over ``app_settings``
  (WBS-2.2). Only a stored ``true`` turns the search on.
- the monthly allowance: ``PostgresAllowance`` (WBS-11.1), through ``PostgresAISearch``.
- the CV summary: the reader of the profile runtime (WBS-3.1, WBS-4.2).
- the models: the LLM gateway and the embedding client of the AI foundation (WBS-14.5).
  The ranker can have its own model server (``AI_SEARCH_LLM_*``, see ``ranker_settings``).
"""

import logging
import math
import os
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.service import SettingsReader
from app.ai import build_embedding_client, build_llm_gateway
from app.ai.config import AISettings
from app.ai_search.postgres import PostgresAISearch
from app.ai_search.ranking import Ranker
from app.credits.profile_runtime import AllowanceQueries, SettingsSnapshots
from app.credits.service import PostgresCredits
from app.eligibility.service import EligibilityService

logger = logging.getLogger(__name__)

RANKER_PREFIX = "AI_SEARCH_LLM_"
# The values that the ranker can have for itself. The key is the name after the prefix, which
# is also the name after "LLM_" in the settings of the AI foundation.
RANKER_VALUES = ("BASE_URL", "MODEL", "API_KEY", "TEMPERATURE", "REASONING_EFFORT")


def ranker_settings(env: Mapping[str, str] | None = None) -> AISettings:
    """The model settings of the Most Fitting ranker.

    With no ``AI_SEARCH_LLM_BASE_URL`` they are the ``LLM_*`` settings, as before. With it,
    the ranker has its own model server: ``AI_SEARCH_LLM_MODEL`` (necessary), ``_API_KEY``,
    ``_TEMPERATURE``, ``_REASONING_EFFORT`` and ``_TIMEOUT_SECONDS``. A value that is not set
    takes the default of the AI foundation, never the ``LLM_*`` value: a key or a time limit of
    one server is not correct for another. ``LLM_MAX_RETRIES`` and the embedding settings stay
    as they are.

    Why: the CV summary must stay on a local model (WBS-4.2), and that rule is on ``LLM_*``.
    The ranker sends less: the skills and interests of the CV summary and the opportunity
    texts, never the CV. So one installation can rank with a hosted model.

    A wrong value raises ``ValueError`` with the name of the variable and without its value.
    """
    env = os.environ if env is None else env
    shared = AISettings.from_env(env)
    if not env.get(RANKER_PREFIX + "BASE_URL", "").strip():
        return shared

    if not env.get(RANKER_PREFIX + "MODEL", "").strip():
        raise ValueError(
            f"{RANKER_PREFIX}MODEL must name a model when {RANKER_PREFIX}BASE_URL is set"
        )
    # The same names after "LLM_", so the AI foundation reads and checks them as its own.
    own = {
        "LLM_" + name: env[RANKER_PREFIX + name]
        for name in RANKER_VALUES
        if RANKER_PREFIX + name in env
    }
    own["LLM_BASE_URL"] = own["LLM_BASE_URL"].strip()
    own["LLM_MODEL"] = own["LLM_MODEL"].strip()
    try:
        settings = AISettings.from_env(own)
    except ValueError:
        # The only number among these values. The message must not repeat the value.
        raise ValueError(f"{RANKER_PREFIX}TEMPERATURE must be a finite number or empty") from None
    timeout = settings.llm_timeout_s  # the default of the AI foundation: 12 s (NFR-17)
    if RANKER_PREFIX + "TIMEOUT_SECONDS" in env:
        try:
            timeout = float(env[RANKER_PREFIX + "TIMEOUT_SECONDS"])
        except ValueError:
            timeout = math.nan
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError(f"{RANKER_PREFIX}TIMEOUT_SECONDS must be a number of seconds above 0")
    return replace(
        shared,
        llm_base_url=settings.llm_base_url,
        llm_model=settings.llm_model,
        llm_api_key=settings.llm_api_key,
        llm_temperature=settings.llm_temperature,
        llm_reasoning_effort=settings.llm_reasoning_effort,
        llm_timeout_s=timeout,
    )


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
        return await runtime.summary_reader.text(student_id)


def build_ai_search(
    state: Any,
    sessions: async_sessionmaker[AsyncSession],
    eligibility: EligibilityService,
    *,
    ranker: Ranker | None = None,
) -> PostgresAISearch:
    """``state`` is ``app.state``. Tests give a ``ranker`` with scripted models."""
    if ranker is None:
        models = ranker_settings()
        # The host and the model only: an address can carry a key.
        logger.info(
            "ai_search ranker model=%s host=%s",
            models.llm_model,
            httpx.URL(models.llm_base_url).host,
        )
        ranker = Ranker(build_embedding_client(), build_llm_gateway(models))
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
        ranker=ranker,
    )
