"""Fakes and builders for the AI search tests (WBS-8.2).

This file imports ``app.ai_search`` only inside the builders, so the other test files run
when that module is missing. The fakes for the modules of other owners (CV summary 4.2,
feature switch 2.2, AI allowance 11.1) are here, not in ``backend/app``.
"""

import asyncio
import json
import math
from datetime import date
from types import SimpleNamespace

import pytest

from app.ai import EmbeddingClient, LLMGateway
from app.ai.embeddings import QUERY_PREFIX, EmbeddingBatch
from app.ai.errors import AIProviderError
from app.ai.llm import ChatReply
from app.eligibility.models import Education, Opportunity, Profile, Requirement
from app.eligibility.service import EligibilityService, InMemoryStore

TODAY = date(2026, 11, 28)
STUDENT = "student-elif-42"
SUMMARY = "Skills: Python, PyTorch. Interests: medical image segmentation."
ELIGIBLE = {"vision", "nlp"}


# --- Opportunities ---------------------------------------------------------------------------


def numbered_pool(n: int) -> list[Opportunity]:
    """Opportunities o00, o01, ... with the titles "Position 00", "Position 01", ..."""
    return [
        Opportunity(id=f"o{i:02d}", title=f"Position {i:02d}", description=f"Work of lab {i:02d}.")
        for i in range(n)
    ]


def descending(pool: list[Opportunity]) -> dict[str, float]:
    """Similarities for ``ScriptedEmbedder``: the first opportunity is the most similar."""
    return {o.title: 0.99 - 0.01 * i for i, o in enumerate(pool)}


def requirement(rid: str, rule_type: str, must_have: bool = True, **threshold) -> Requirement:
    return Requirement(id=rid, rule_type=rule_type, threshold=threshold, must_have=must_have)


def student_world() -> tuple[list[Opportunity], Profile]:
    """For STUDENT, only "vision" and "nlp" are eligible."""
    opportunities = [
        Opportunity(
            id="vision",
            title="Medical image segmentation assistant",
            description="PyTorch models for MRI segmentation.",
            institution="ITU",
            requirements=[
                requirement("r1", "skill", skill="PyTorch"),
                requirement("p1", "skill", must_have=False, skill="medical imaging"),
                requirement("p2", "language", must_have=False, code="en", min="B2"),
                requirement("p3", "skill", must_have=False, skill="Python"),
            ],
        ),
        Opportunity(
            id="nlp",
            title="Turkish NLP intern",
            description="Python text classification for Turkish.",
            requirements=[requirement("r1", "skill", skill="Python")],
        ),
        Opportunity(
            id="msc",
            title="MSc in power systems",
            description="Grid stability.",
            requirements=[requirement("r1", "degree_level", min="bachelor")],
        ),
        Opportunity(
            id="closed",
            title="Closed Python position",
            description="Python and PyTorch.",
            status="closed",
        ),
        Opportunity(
            id="unknown",
            title="Python tutor",
            description="Python lessons in English.",
            requirements=[requirement("r1", "language", code="en", min="B2")],
        ),
    ]
    profile = Profile(
        student_id=STUDENT,
        education=[Education(degree_level="bachelor_student", field="Marine Biology")],
        skills=["Python", "PyTorch"],
    )
    return opportunities, profile


# --- AI fakes --------------------------------------------------------------------------------


class ScriptedEmbedder:
    """Embedding backend with fixed similarities.

    ``similarity`` maps a part of a document text (for example the title) to the cosine
    similarity between that document and every query. A text with no entry gets 0.
    """

    model = "scripted-embedder"

    def __init__(
        self,
        similarity: dict[str, float] | None = None,
        *,
        delay_s: float = 0,
        error: Exception | None = None,
        fail_on: str | None = None,
    ) -> None:
        self.similarity = similarity or {}
        self.delay_s = delay_s
        self.error = error  # raised by every call
        self.fail_on = fail_on  # a call that has a text with this part fails
        self.calls: list[list[str]] = []
        self.failed_calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> EmbeddingBatch:
        self.calls.append(list(texts))
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.error:
            raise self.error
        if self.fail_on and any(self.fail_on in t for t in texts):
            self.failed_calls.append(list(texts))
            raise AIProviderError("embedding server error", retryable=True)
        return EmbeddingBatch([self._vector(t) for t in texts], len(texts))

    def _vector(self, text: str) -> list[float]:
        if text.startswith(QUERY_PREFIX):
            s = 1.0
        else:
            parts = sorted((p for p in self.similarity if p in text), key=len, reverse=True)
            s = self.similarity[parts[0]] if parts else 0.0
        return [s, math.sqrt(1 - s * s)] + [0.0] * 1022

    @property
    def query_texts(self) -> list[str]:
        return [t for call in self.calls for t in call if t.startswith(QUERY_PREFIX)]

    @property
    def document_texts(self) -> list[str]:
        return [t for call in self.calls for t in call if not t.startswith(QUERY_PREFIX)]

    @property
    def document_calls(self) -> list[list[str]]:
        return [c for c in self.calls if not any(t.startswith(QUERY_PREFIX) for t in c)]


def schema_ids(schema) -> list[str]:
    """The opportunity ids that the schema of one LLM call allows (D-8.2-03)."""
    found: list[str] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            prop = node.get("properties", {}).get("opportunity_id")
            if prop:
                found.extend(prop.get("enum") or [prop["const"]])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema.model_json_schema())
    return found


def ranking_answer(ids: list[str], scores: dict[str, int] | None = None) -> str:
    """A valid LLM answer for one batch."""
    scores = scores or {}
    return json.dumps(
        {
            "rankings": [
                {"opportunity_id": i, "score": scores.get(i, 50), "fit": f"Fits {i}.", "gap": ""}
                for i in ids
            ]
        }
    )


class ScoringLLM:
    """Chat backend that answers each batch with the scores of the test.

    It reads the ids of the batch from the schema of the call. A batch with an id in
    ``fail_ids`` gets ``failure``: an exception is raised, a text is returned as the answer.
    """

    model = "scoring-llm"

    def __init__(
        self,
        scores: dict[str, int] | None = None,
        *,
        delay_s: float = 0,
        fail_ids: set[str] | None = None,
        failure: Exception | str = "not json",
    ) -> None:
        self.scores = scores or {}
        self.delay_s = delay_s
        self.fail_ids = fail_ids or set()
        self.failure = failure
        self.calls: list[dict] = []
        self.batches: list[list[str]] = []
        self.in_flight = 0
        self.max_in_flight = 0
        self.started = asyncio.Event()  # set when the first call arrives

    async def complete(self, messages, schema) -> ChatReply:
        ids = schema_ids(schema)
        self.calls.append({"messages": list(messages), "schema": schema})
        self.batches.append(ids)
        self.started.set()
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(self.delay_s)
        finally:
            self.in_flight -= 1
        if self.fail_ids & set(ids):
            if isinstance(self.failure, Exception):
                raise self.failure
            return ChatReply(self.failure, 10, 5)
        return ChatReply(ranking_answer(ids, self.scores), 10, 5)

    @property
    def text(self) -> str:
        """Everything that was sent to the LLM."""
        return "\n".join(m["content"] for call in self.calls for m in call["messages"])


# --- Fakes for the modules of other owners ---------------------------------------------------


class FakeSummaries:
    """CV summaries (WBS-4.2)."""

    def __init__(self, summaries: dict[str, str]) -> None:
        self.summaries = summaries

    async def text(self, student_id: str) -> str | None:
        return self.summaries.get(student_id)


class FakeSwitch:
    """Feature switches of the admin panel (WBS-2.2)."""

    def __init__(self, on: bool = True) -> None:
        self.on = on
        self.asked: list[str] = []

    async def is_on(self, feature: str) -> bool:
        self.asked.append(feature)
        return self.on


class FakeAllowance:
    """Monthly AI allowance (WBS-11.1): reserve, then settle or release."""

    def __init__(self, runs_left: int = 10) -> None:
        self.runs_left = runs_left
        self.reserve_calls: list[tuple[str, str, str]] = []
        self.open: set[str] = set()
        self.settled: list[str] = []
        self.released: list[str] = []

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        self.reserve_calls.append((student_id, feature, key))
        # A reservation takes capacity until it is released (data-contract.md).
        if self.runs_left - len(self.settled) - len(self.open) <= 0:
            return None
        reservation = f"reservation-{len(self.reserve_calls)}"
        self.open.add(reservation)
        return reservation

    async def settle(self, reservation: str) -> None:
        self.open.remove(reservation)
        self.settled.append(reservation)

    async def release(self, reservation: str) -> None:
        self.open.remove(reservation)
        self.released.append(reservation)


class BrokenStore(InMemoryStore):
    """A store whose opportunity query fails."""

    async def open_opportunities(self):
        raise RuntimeError("database is down")


# --- Builders --------------------------------------------------------------------------------


@pytest.fixture
def make_ranker():
    """Builds the ``Ranker`` with fakes. Unit tests never call a real model."""

    def build(
        *,
        similarity: dict[str, float] | None = None,
        scores: dict[str, int] | None = None,
        llm=None,
        embedder=None,
        llm_timeout_s: float = 12,
        embedding_timeout_s: float = 4,
        max_retries: int = 0,
        **ranker_options,
    ) -> SimpleNamespace:
        from app.ai_search.ranking import Ranker

        llm = llm or ScoringLLM(scores)
        embedder = embedder or ScriptedEmbedder(similarity)
        usage: list = []
        ranker = Ranker(
            embedder=EmbeddingClient(
                embedder, timeout_s=embedding_timeout_s, on_usage=usage.append
            ),
            llm=LLMGateway(
                llm, timeout_s=llm_timeout_s, max_retries=max_retries, on_usage=usage.append
            ),
            **ranker_options,
        )
        return SimpleNamespace(ranker=ranker, llm=llm, embedder=embedder, usage=usage)

    return build


@pytest.fixture
def make_search(make_ranker):
    """Builds the ``AISearchService`` for STUDENT with fakes."""

    def build(
        *,
        summary: str | None = SUMMARY,
        switch_on: bool = True,
        runs_left: int = 10,
        store=None,
        **ranker_arguments,
    ) -> SimpleNamespace:
        from app.ai_search.service import AISearchService

        opportunities, profile = student_world()
        store = store or InMemoryStore(opportunities, [profile])
        ranker_arguments.setdefault(
            "similarity", {"Medical image segmentation": 0.9, "Turkish NLP": 0.6}
        )
        parts = make_ranker(**ranker_arguments)
        parts.store = store
        parts.switch = FakeSwitch(switch_on)
        parts.allowance = FakeAllowance(runs_left)
        parts.search = AISearchService(
            eligibility=EligibilityService(store, today=lambda: TODAY),
            summaries=FakeSummaries({STUDENT: summary} if summary else {}),
            switch=parts.switch,
            allowance=parts.allowance,
            ranker=parts.ranker,
        )
        return parts

    return build
