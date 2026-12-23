"""Who gets the paragraph and the inferred interests of a CV summary (FR-19, NFR-06, NFR-07).

Only a model server on the same machine gets them, over a direct connection. A hosted or an
unknown recipient, and the default text of the reader, have the two checked lists only.
"""

import json
from contextlib import asynccontextmanager
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from ai_search_fakes import (
    SUMMARY,
    FakeAllowance,
    FakeSwitch,
    ScoringLLM,
    ScriptedEmbedder,
    numbered_pool,
)

from app.ai import AISettings
from app.ai.embeddings import EmbeddingClient, OpenAICompatibleEmbeddingBackend
from app.ai.llm import LLMGateway, OpenAICompatibleChatBackend
from app.ai.recipient import is_local_recipient
from app.ai_search.ranking import Ranker
from app.ai_search.runtime import build_ranker
from app.ai_search.service import AISearchService, Outcome
from app.cv_summary.models import CvSummary, CvSummaryResult
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_summary_reader import CvSummaryReader

LOCAL = "http://127.0.0.1:11434/v1"
HOSTED = "https://models.example.com/v1"
PARAGRAPH = "Developed Python scripts to analyze sensor data for a campus robotics project."
ADDRESS = "Home address: 123 Example Street, District Nine"
LISTS = {"skills": ["Python"], "interests": ["Robotics"]}
POLICY = CvConsentPolicy(revision="test", external_services=())


def backends(settings: AISettings, client: httpx.AsyncClient | None = None):
    client = client or httpx.AsyncClient(trust_env=False)
    return (
        OpenAICompatibleChatBackend(settings, client),
        OpenAICompatibleEmbeddingBackend(settings, client),
    )


@pytest.mark.parametrize(
    "url, compose, key, local",
    [
        (LOCAL, False, "", True),
        ("http://localhost:11434/v1", False, "", True),
        ("http://host.docker.internal:11434/v1", True, "", True),
        ("http://ollama:11434/v1", True, "", True),
        # a Compose name outside the Compose setting, and an address that only looks local
        ("http://host.docker.internal:11434/v1", False, "", False),
        ("http://127.0.0.1.example.com:11434/v1", False, "", False),
        ("http://127.0.0.1:11434/v1@example.com", False, "", False),
        (HOSTED, False, "", False),
        (LOCAL, False, "synthetic-key", False),  # a key is for a hosted server
    ],
)
def test_only_a_known_local_address_is_a_local_recipient(url, compose, key, local):
    settings = AISettings(
        llm_base_url=url,
        embedding_base_url=url,
        llm_api_key=key,
        embedding_api_key=key,
        local_ai_compose=compose,
    )
    assert [is_local_recipient(backend) for backend in backends(settings)] == [local, local]


def test_an_unknown_backend_a_proxy_or_a_redirect_is_not_local():
    settings = AISettings(llm_base_url=LOCAL, embedding_base_url=LOCAL)
    for client in (
        httpx.AsyncClient(trust_env=True),  # a proxy of the environment can get the text
        httpx.AsyncClient(trust_env=False, follow_redirects=True),
    ):
        assert not any(is_local_recipient(backend) for backend in backends(settings, client))
    assert not is_local_recipient(ScoringLLM())
    assert not is_local_recipient(ScriptedEmbedder())


# ---- the reader


class Repository:
    def __init__(self, result):
        self.result = result

    async def get_current(self, user_id, *, consent_version):
        return self.result


def reader_with(**fields) -> CvSummaryReader:
    result = CvSummaryResult(status="ready", summary=CvSummary(**fields))

    @asynccontextmanager
    async def transactions():
        yield Repository(result)

    return CvSummaryReader(transactions=transactions, consent_policy=POLICY)


async def test_the_default_text_has_the_two_lists_and_the_local_text_has_all():
    student = str(uuid4())
    reader = reader_with(**LISTS, highlights=PARAGRAPH, inferred_interests=["Data science"])

    assert json.loads(await reader.text(student)) == LISTS
    assert json.loads(await reader.local_text(student)) == {
        **LISTS,
        "highlights": PARAGRAPH,
        "inferred_interests": ["Data science"],
    }

    # A paragraph and no list: there is nothing for a recipient that gets only the lists.
    only = reader_with(skills=[], interests=[], highlights=PARAGRAPH)
    assert await only.text(student) is None
    assert PARAGRAPH in await only.local_text(student)


async def test_an_unsafe_stored_paragraph_is_not_read():
    student = uuid4()
    reader = reader_with(**LISTS, highlights=f"{PARAGRAPH} {ADDRESS}")

    assert (await reader.get(student)).summary == CvSummary(**LISTS)
    assert json.loads(await reader.local_text(str(student))) == LISTS


# ---- the two calls of Most Fitting


class Wire:
    """A model server without a network: it keeps what each of the two calls sends."""

    def __init__(self, fit: str | None = None) -> None:
        self.fit = fit  # what the ranker says about the student; None: the ranker fails
        self.sent = {"embeddings": "", "completions": ""}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        path = request.url.path.rsplit("/", 1)[-1]
        self.sent[path] += json.dumps(body, ensure_ascii=False)
        if path == "embeddings":
            vectors = [
                {"index": i, "embedding": [1.0] + [0.0] * 1023} for i in range(len(body["input"]))
            ]
            return httpx.Response(200, json={"data": vectors})
        if self.fit is None:
            return httpx.Response(500)  # the prompt is what the test reads
        row = {"opportunity_id": "o00", "score": 80, "fit": self.fit, "gap": ""}
        content = json.dumps({"rankings": [row]})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


class Summaries:
    def __init__(self, reader: CvSummaryReader) -> None:
        self.text = reader.text
        self.local_text = reader.local_text


class Eligibility:
    async def eligible_pool(self, student_id):
        class Row:
            opportunity = numbered_pool(1)[0]
            missing_plus = []

        return [Row()]


async def most_fitting(reader, llm_url: str, embedding_url: str, fit: str | None = None):
    wire = Wire(fit)
    client = httpx.AsyncClient(transport=httpx.MockTransport(wire), trust_env=False)
    settings = AISettings(llm_base_url=llm_url, embedding_base_url=embedding_url)
    chat, embedding = backends(settings, client)
    service = AISearchService(
        eligibility=Eligibility(),
        summaries=Summaries(reader),
        switch=FakeSwitch(),
        allowance=FakeAllowance(),
        ranker=Ranker(EmbeddingClient(embedding), LLMGateway(chat, max_retries=0)),
    )
    result = await service.run(str(uuid4()), "key")
    return result, wire.sent["completions"], wire.sent["embeddings"]


@pytest.mark.parametrize("llm_url", [LOCAL, HOSTED])
@pytest.mark.parametrize("embedding_url", [LOCAL, HOSTED])
async def test_each_call_gets_the_paragraph_only_when_its_recipient_is_local(
    llm_url, embedding_url
):
    reader = reader_with(**LISTS, highlights=PARAGRAPH, inferred_interests=["Data science"])

    _, prompt, query = await most_fitting(reader, llm_url, embedding_url)

    for sent, url in ((prompt, llm_url), (query, embedding_url)):
        assert "Python" in sent and "Robotics" in sent
        assert ("sensor data" in sent) is (url == LOCAL)
        assert ("Data science" in sent) is (url == LOCAL)


@pytest.mark.parametrize("llm_url", [LOCAL, HOSTED])
async def test_a_reason_is_checked_against_the_text_that_the_ranker_got(llm_url):
    reader = reader_with(**LISTS, highlights="Deployed two web services with Docker.")
    fit = "Your Docker experience fits this position."

    result, _, _ = await most_fitting(reader, llm_url, LOCAL, fit)

    # Docker is only in the paragraph. A hosted ranker did not get it: it cannot know it.
    assert (result.items[0].reason == fit) is (llm_url == LOCAL)


async def test_an_address_of_a_stored_paragraph_reaches_no_call():
    reader = reader_with(**LISTS, highlights=f"{PARAGRAPH} {ADDRESS}")

    _, prompt, query = await most_fitting(reader, LOCAL, LOCAL)

    for sent in (prompt, query):
        assert "Python" in sent
        assert "Example Street" not in sent and "District Nine" not in sent


@pytest.mark.parametrize("urls", [(LOCAL, HOSTED), (HOSTED, LOCAL), (HOSTED, HOSTED)])
async def test_a_paragraph_with_no_list_needs_two_local_recipients(urls):
    reader = reader_with(skills=[], interests=[], highlights=PARAGRAPH)

    result, prompt, query = await most_fitting(reader, *urls)
    assert result.outcome is Outcome.NO_CV_SUMMARY and not prompt and not query

    result, prompt, query = await most_fitting(reader, LOCAL, LOCAL)
    assert result.outcome is Outcome.OK
    assert "sensor data" in prompt and "sensor data" in query


async def test_the_ranker_of_the_application_connects_directly_to_a_local_server(make_ranker):
    local = AISettings(llm_base_url=LOCAL, embedding_base_url=LOCAL)
    switch = FakeSwitch()
    ranker = build_ranker(local, switch)
    assert ranker.reads_local_text() and ranker.switch is switch
    hosted_llm = build_ranker(replace(local, llm_base_url=HOSTED), switch)
    assert hosted_llm.reads_local_text() and not hosted_llm.only_local()
    hosted = build_ranker(replace(local, llm_base_url=HOSTED, embedding_base_url=HOSTED), switch)
    assert not hosted.reads_local_text()

    # An unknown backend never gets the local text, also when a caller gives it.
    parts = make_ranker()
    await parts.ranker.rank(SUMMARY, numbered_pool(1), local_summary="a private paragraph")
    assert "a private paragraph" not in parts.llm.text + "".join(parts.embedder.query_texts)
