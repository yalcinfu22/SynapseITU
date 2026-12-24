"""The AI search of the running application, built from the real parts (WBS-8.2).

Each part belongs to its module; this file only connects them:

- the feature switch and the credit parameters: ``SettingsReader`` over ``app_settings``
  (WBS-2.2). Only a stored ``true`` turns the search on.
- the monthly allowance: ``PostgresAllowance`` (WBS-11.1), through ``PostgresAISearch``.
- the CV summary: the reader of the profile runtime (WBS-3.1, WBS-4.2).
- the models: the LLM gateway and the embedding client of the AI foundation (WBS-14.5).
  The ranker can have its own model server (``AI_SEARCH_LLM_*``, see ``ranker_settings``).
  The embedding model can be kept loaded (``AI_SEARCH_KEEP_WARM_SECONDS``, see
  ``keep_embedding_warm``).
"""

import asyncio
import logging
import math
import os
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import Any, Literal
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.service import SettingsReader
from app.ai import build_embedding_client, build_llm_gateway
from app.ai.config import AISettings
from app.ai.embeddings import EmbeddingClient, OpenAICompatibleEmbeddingBackend
from app.ai.recipient import is_local_url
from app.ai_search.ports import FeatureSwitch
from app.ai_search.postgres import PostgresAISearch
from app.ai_search.ranking import FEATURE, Ranker
from app.credits.profile_runtime import AllowanceQueries, SettingsSnapshots
from app.credits.service import PostgresCredits
from app.eligibility.service import EligibilityService
from app.profiles.service import ProfileAccessDenied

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
    A hosted ranker gets less: the skills and interests of the CV summary and the opportunity
    texts, never the paragraph and never the CV (``Ranker.rank``). So one installation can rank with a hosted model.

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


KEEP_WARM = "AI_SEARCH_KEEP_WARM_SECONDS"
KEEP_WARM_MINIMUM_S = 30
# One warm-up request can wait for the model server to load the model from the disk.
WARM_UP_LIMIT_S = 60.0
WARM_UP_TEXT = "warm-up"  # a fixed text: no data of a student or an opportunity


def keep_warm_seconds(env: Mapping[str, str] | None = None) -> float | None:
    """The interval of the keep-warm requests, or None (off, the default).

    ``AI_SEARCH_KEEP_WARM_SECONDS`` not set, empty or 0: off. A number from 30: on. For a
    local Ollama use 240: it unloads a model after 5 minutes without a request.
    """
    env = os.environ if env is None else env
    text = env.get(KEEP_WARM, "").strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        seconds = math.nan
    if seconds == 0:
        return None
    if not math.isfinite(seconds) or seconds < KEEP_WARM_MINIMUM_S:
        raise ValueError(
            f"{KEEP_WARM} must be 0 (off) or a number of seconds from {KEEP_WARM_MINIMUM_S}"
        )
    return seconds


def warm_embedding_client(settings: AISettings | None = None) -> EmbeddingClient:
    """The embedding client of the application with the long limit of a warm-up request.

    The limit of a search stays the one of the settings (NFR-17): this client is only for
    ``keep_embedding_warm``.
    """
    settings = replace(settings or AISettings.from_env(), embedding_timeout_s=WARM_UP_LIMIT_S)
    return EmbeddingClient(
        OpenAICompatibleEmbeddingBackend(settings),
        dimensions=settings.embedding_dimensions,
        timeout_s=WARM_UP_LIMIT_S,
    )


async def keep_embedding_warm(
    embedder: Any,
    interval_s: float,
    switch: FeatureSwitch,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Sends one small embedding request now and then again each ``interval_s`` seconds.

    Why: a local model server unloads a model that nobody uses. The first search after that
    waits for the load, the embedding limit of NFR-17 ends, and the ranking falls back to the
    full-text order (FR-39). This loop is a background job of the application: it does not
    delay the start, and the application cancels it at shutdown.

    A failure never ends the loop and never reaches a request. The log gets one line when the
    state changes (warm, not warm), not one line for each try, and only the kind of the error.
    """
    warm: bool | None = None
    while True:
        started = time.perf_counter()
        try:
            enabled = await switch.is_on(FEATURE) is True
            if enabled:
                await embedder.embed([WARM_UP_TEXT], kind="document", feature="ai_search_warm_up")
        except Exception as error:  # noqa: BLE001 - a background loop must not end at an error
            if warm is not False:
                logger.warning(
                    "ai_search embedding model is not warm: %s; a search can fall back to "
                    "the full-text order",
                    type(error).__name__,
                )
            warm = False
        else:
            if enabled and warm is not True:
                logger.info(
                    "ai_search embedding model is warm (%.1f s)", time.perf_counter() - started
                )
            warm = True if enabled else None
        await sleep(interval_s)


class RuntimeCvSummaries:
    """``CvSummaries`` over the summary reader of the profile runtime.

    The runtime starts with the application and can be off (``app.state.profile_runtime`` is
    ``None``). Then no student has a summary, and the search answers ``no_cv_summary``.
    """

    def __init__(self, state: Any) -> None:
        self._state = state

    async def text(self, student_id: str) -> str | None:
        return await self._read("text", student_id)

    async def local_text(self, student_id: str) -> str | None:
        return await self._read("local_text", student_id)

    async def _read(self, method: Literal["text", "local_text"], student_id: str) -> str | None:
        runtime = getattr(self._state, "profile_runtime", None)
        if runtime is None:
            return None
        try:
            UUID(student_id)
        except (ValueError, TypeError, AttributeError):
            return None
        try:
            return await getattr(runtime.summary_reader, method)(student_id)
        except ProfileAccessDenied:
            # The account may have been suspended or erased since eligibility selection.
            return None


def build_ranker(models: AISettings, switch: FeatureSwitch) -> Ranker:
    """A model server on this machine gets a direct connection: no proxy of the environment
    can read the paragraph of a CV. A hosted server keeps the default client."""

    def direct(url: str) -> Any:
        return httpx.AsyncClient(trust_env=False) if is_local_url(models, url) else None

    return Ranker(
        build_embedding_client(models, client=direct(models.embedding_base_url)),
        build_llm_gateway(models, client=direct(models.llm_base_url)),
        switch=switch,
    )


def build_ai_search(
    state: Any,
    sessions: async_sessionmaker[AsyncSession],
    eligibility: EligibilityService,
    *,
    ranker: Ranker | None = None,
) -> PostgresAISearch:
    """``state`` is ``app.state``. Tests give a ``ranker`` with scripted models."""
    settings = SettingsReader(SettingsSnapshots(sessions))
    if ranker is None:
        models = ranker_settings()
        # The host and the model only: an address can carry a key.
        logger.info(
            "ai_search ranker model=%s host=%s",
            models.llm_model,
            httpx.URL(models.llm_base_url).host,
        )
        ranker = build_ranker(models, settings)
        interval = keep_warm_seconds()
        jobs = getattr(state, "background_jobs", None)
        if interval is not None and jobs is not None:
            # Only the embedding model. A hosted ranker needs no warm-up and each request
            # to it costs; a local chat model is not kept loaded by this loop.
            client = warm_embedding_client()
            jobs.append(lambda: keep_embedding_warm(client, interval, settings))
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
