"""Ranks opportunities by fit with a CV summary (WBS-8.2, D-8.2-03 to D-8.2-05, D-8.2-09).

The Ranker gets the CV summary text of one student and the opportunities. It does not get the
CV, the profile or the account of the student. The CV summary is personal data of the student,
and the Ranker sends it to two model servers:

- to the LLM of the ranker settings (``app.ai_search.runtime.ranker_settings``): the CV summary,
  and the id, the title, the institution and the first 1000 characters of the description of
  each opportunity of the shortlist (``prompt``);
- to the embedding model: the CV summary, and the title, the description and the institution
  of each opportunity of the pool that has no vector in the cache of the Ranker.

Before it sends a text, the Ranker removes e-mail addresses and phone numbers from it
(``remove_contacts``, NFR-07). It does not check a text for names or for other personal data.
That the summary has only skills and interests is a rule of the summary worker of the profile
module, not of the Ranker.
"""

import asyncio
import hashlib
import logging
import math
import re
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit

from app.ai import EmbeddingClient, LLMGateway
from app.ai.errors import AIError, AIResponseError, FeatureSwitchedOff
from app.ai.recipient import is_local_recipient
from app.ai_search.grounding import checked_reason, required_entries
from app.ai_search.ports import FeatureSwitch
from app.ai_search.prompts import (  # noqa: F401  (the names that callers import from here)
    DESCRIPTION_LIMIT,
    REASON_LANGUAGE,
    SUMMARY_NAME,
    SUMMARY_RULE,
    SYSTEM_PROMPT,
    Language,
    batch_schema,
    prompt,
    sent_text,
    system_prompt,
)
from app.eligibility.models import Opportunity
from app.redaction import remove_contacts
from app.text import tokenize

FEATURE = "ai_search"
logger = logging.getLogger(__name__)


class Mode(StrEnum):
    LLM = "llm"
    SIMILARITY = "similarity"  # fallback when the LLM fails (FR-39)
    FULL_TEXT = "full_text"  # fallback when the embedding fails (FR-39)


@dataclass(frozen=True)
class Ranked:
    opportunity: Opportunity
    reason: str | None  # None in a fallback; the page shows a note for the mode


@dataclass(frozen=True)
class Ranking:
    mode: Mode
    items: list[Ranked]


DETAIL_LIMIT = 200
_URL = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>]+")
_BEARER = re.compile(r"(?i)\bbearer\s+[^\s'\",;]+")
_SECRET_PAIR = re.compile(
    r"(?i)\b(api[_-]?key|key|token|secret|password|sig)(\s*[=:]\s*)[^\s&'\",;]+"
)


def _address(match: re.Match[str]) -> str:
    """Only scheme, host, port and path: no user info, query or fragment."""
    text = match.group(0).rstrip(".:")
    tail = match.group(0)[len(text) :]
    try:
        parts = urlsplit(text)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return "[address]" + tail
    return f"{parts.scheme}://{host}{port}{parts.path}{tail}"


def _safe_detail(text: str) -> str:
    """The message of a provider error without credentials, capped at DETAIL_LIMIT."""
    text = _URL.sub(_address, text)
    text = _BEARER.sub("Bearer [redacted]", text)
    text = _SECRET_PAIR.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", text)
    return text[:DETAIL_LIMIT]


def log_fallback(stage: str, mode: Mode, error: AIError, seconds: float) -> None:
    """One line for each fallback (FR-39), so that an operator sees why a ranking has no
    reasons, and after how many seconds the stage failed. No personal data (NFR-07, NFR-19): the message of a provider error or a timeout
    has only the address, the status and the limit. An invalid answer gives only its kind,
    because its message comes from the model's words.
    """
    detail = "" if isinstance(error, AIResponseError) else f" detail={_safe_detail(str(error))}"
    logger.warning(
        "ai_search fallback stage=%s mode=%s seconds=%.1f error=%s%s",
        stage,
        mode.value,
        seconds,
        type(error).__name__,
        detail,
    )


def _cosine(a: list[float], b: list[float]) -> float:
    # The embedding client returns vectors of length 1.
    return sum(x * y for x, y in zip(a, b, strict=True))


class Ranker:
    def __init__(
        self,
        embedder: EmbeddingClient,
        llm: LLMGateway,
        *,
        shortlist_size: int = 20,
        batch_size: int = 5,
        chunk_size: int = 16,
        cache_size: int = 5000,
        switch: FeatureSwitch | None = None,
    ) -> None:
        self.embedder = embedder
        self.llm = llm
        self.shortlist_size = shortlist_size
        self.batch_size = batch_size
        self.chunk_size = chunk_size
        self.cache_size = cache_size
        self.switch = switch
        # Opportunity vectors only. The CV summary vector is personal data and is
        # never cached (NFR-06; data-contract.md, line 97).
        self._cache: dict[tuple[str, str], list[float]] = {}

    def reads_local_text(self) -> bool:
        """At least one of the two calls goes to a model on this machine."""
        return is_local_recipient(self.embedder.backend) or is_local_recipient(self.llm.backend)

    def only_local(self) -> bool:
        return is_local_recipient(self.embedder.backend) and is_local_recipient(self.llm.backend)

    async def rank(
        self,
        summary: str,
        pool: list[Opportunity],
        *,
        language: Language = "en",
        local_summary: str | None = None,
    ) -> Ranking:
        """``summary`` can go to each recipient. ``local_summary`` has the paragraph of the CV
        also: a call gets it only when its own recipient is on this machine."""
        if not pool:
            return Ranking(Mode.LLM, [])
        # One boundary for the LLM and the embedding provider (NFR-07): see also prompt().
        summary = remove_contacts(summary)
        local_summary = remove_contacts(local_summary) if local_summary else summary
        for_embedder = local_summary if is_local_recipient(self.embedder.backend) else summary
        for_llm = local_summary if is_local_recipient(self.llm.backend) else summary
        started = time.perf_counter()
        try:
            similarity = await self._similarity(for_embedder, pool)
        except FeatureSwitchedOff:
            raise
        except AIError as error:
            log_fallback("embedding", Mode.FULL_TEXT, error, time.perf_counter() - started)
            return self._full_text(summary, pool)

        order = sorted(range(len(pool)), key=lambda i: -similarity[i])
        shortlist = [pool[i] for i in order[: self.shortlist_size]]
        started = time.perf_counter()
        try:
            scores = await self._llm_scores(for_llm, shortlist, language)
        except FeatureSwitchedOff:
            raise
        except AIError as error:
            log_fallback("llm", Mode.SIMILARITY, error, time.perf_counter() - started)
            return Ranking(Mode.SIMILARITY, [Ranked(o, None) for o in shortlist])

        position = {o.id: n for n, o in enumerate(shortlist)}  # ties: similarity order
        ranked = sorted(shortlist, key=lambda o: (-scores[o.id][0], position[o.id]))
        # The code decides what a reason may name; the model only writes it. No new call.
        reasons = {
            o.id: checked_reason(
                *scores[o.id][1:], for_llm, sent_text(o), language, required_entries(o)
            )
            for o in ranked
        }
        replaced = sum(was_replaced for _, was_replaced in reasons.values())
        if replaced:
            # Counts only: the reason is the model's words about the student (NFR-07).
            logger.info("ai_search reasons reason_replaced=%d of %d", replaced, len(reasons))
        return Ranking(Mode.LLM, [Ranked(o, reasons[o.id][0]) for o in ranked])

    # -- embeddings ----------------------------------------------------------------------

    async def _admit_attempt(self) -> bool:
        if self.switch is not None and await self.switch.is_on(FEATURE) is not True:
            raise FeatureSwitchedOff
        return True

    async def _embed(
        self, texts: list[str], *, kind: Literal["query", "document"]
    ) -> list[list[float]]:
        await self._admit_attempt()
        return await self.embedder.embed(texts, kind=kind, feature=FEATURE)

    def _key(self, text: str) -> tuple[str, str]:
        return (self.embedder.backend.model, hashlib.sha256(text.encode()).hexdigest())

    async def _similarity(self, summary: str, pool: list[Opportunity]) -> list[float]:
        query, documents = await asyncio.gather(
            self._embed([summary], kind="query"),
            self._document_vectors([remove_contacts(o.search_text()) for o in pool]),
            return_exceptions=True,
        )
        if isinstance(query, FeatureSwitchedOff) or isinstance(documents, FeatureSwitchedOff):
            raise FeatureSwitchedOff
        for result in (query, documents):
            if isinstance(result, BaseException):
                raise result
        return [_cosine(query[0], v) for v in documents]

    async def _document_vectors(self, texts: list[str]) -> list[list[float]]:
        """Embeds only the texts that are not in the cache, in parallel chunks.

        Each chunk that succeeds goes into the cache, also when another chunk fails,
        so a cold cache fills over a few requests (D-8.2-05).
        """
        # The vectors of this request. The cached ones are read now: a store below can drop
        # the oldest entry of a full cache, and that entry can be a text of this request.
        vectors = {t: self._cache[self._key(t)] for t in set(texts) if self._key(t) in self._cache}
        missing = [t for t in dict.fromkeys(texts) if t not in vectors]
        chunks = [missing[i : i + self.chunk_size] for i in range(0, len(missing), self.chunk_size)]
        results = await asyncio.gather(
            *(self._embed(c, kind="document") for c in chunks),
            return_exceptions=True,
        )
        failure = None
        for chunk, result in zip(chunks, results, strict=True):
            if isinstance(result, BaseException):
                if isinstance(result, FeatureSwitchedOff) or failure is None:
                    failure = result
                continue
            for text, vector in zip(chunk, result, strict=True):
                self._store(self._key(text), vector)
                vectors[text] = vector
        if failure:
            raise failure
        return [vectors[t] for t in texts]

    def _store(self, key: tuple[str, str], vector: list[float]) -> None:
        self._cache[key] = vector
        while len(self._cache) > self.cache_size:
            self._cache.pop(next(iter(self._cache)))  # drop the oldest entry

    # -- LLM -----------------------------------------------------------------------------

    async def _llm_scores(
        self, summary: str, shortlist: list[Opportunity], language: Language = "en"
    ) -> dict[str, tuple[int, str, str]]:
        """One call for each batch, in parallel. The first error cancels the other calls."""
        n = math.ceil(len(shortlist) / self.batch_size)
        batches = [shortlist[i::n] for i in range(n)]  # striped: similar mix in each call
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(self._rank_batch(summary, b, language)) for b in batches]
        except* AIError as errors:
            if any(isinstance(error, FeatureSwitchedOff) for error in errors.exceptions):
                raise FeatureSwitchedOff from None
            raise errors.exceptions[0] from None
        scores: dict[str, tuple[int, str, str]] = {}
        for task in tasks:
            scores.update(task.result())
        return scores

    async def _rank_batch(
        self, summary: str, batch: list[Opportunity], language: Language = "en"
    ) -> dict[str, tuple[int, str, str]]:
        ids = [o.id for o in batch]
        result = await self.llm.call(
            prompt(summary, batch),
            batch_schema(ids),
            feature=FEATURE,
            system=system_prompt(language),
            before_attempt=self._admit_attempt,
        )
        return {r.opportunity_id: (r.score, r.fit, r.gap) for r in result.output.rankings}

    # -- full-text fallback ----------------------------------------------------------------

    def _full_text(self, summary: str, pool: list[Opportunity]) -> Ranking:
        """Orders the whole pool by shared terms. Items with no shared term stay at the end."""
        terms = set(tokenize(summary))
        shared = [len(terms & set(tokenize(o.search_text()))) for o in pool]
        order = sorted(range(len(pool)), key=lambda i: -shared[i])  # stable: ties keep pool order
        return Ranking(
            Mode.FULL_TEXT, [Ranked(pool[i], None) for i in order[: self.shortlist_size]]
        )
