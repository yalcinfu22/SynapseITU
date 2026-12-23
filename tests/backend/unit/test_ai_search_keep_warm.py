"""The embedding model of Most Fitting stays loaded (WBS-8.2; FR-39, NFR-17, D-F1).

A local model server unloads a model that nobody uses (Ollama: after 5 minutes). The first
search after that waits for the load, the embedding limit of NFR-17 ends, and the result
falls back to the full-text order. With ``AI_SEARCH_KEEP_WARM_SECONDS`` the application sends
one small embedding request at its start and then again at this interval.
"""

import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from ai_search_fakes import FakeSwitch

from app.ai.errors import AIProviderError, AITimeoutError
from app.ai_search.runtime import (
    WARM_UP_TEXT,
    build_ai_search,
    keep_embedding_warm,
    keep_warm_seconds,
)

LOGGER = "app.ai_search.runtime"


class Embedder:
    """Records the warm-up requests; ``failures`` are raised in order, then it answers."""

    def __init__(self, failures=()):
        self.failures = list(failures)
        self.calls = []

    async def embed(self, texts, *, kind, feature):
        self.calls.append((list(texts), kind, feature))
        if self.failures:
            failure = self.failures.pop(0)
            if failure is not None:
                raise failure
        return [[0.0]]


def sleeper(stop_after: int):
    """A sleep that records the intervals and ends the loop after ``stop_after`` waits."""
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) >= stop_after:
            raise asyncio.CancelledError

    return sleep, waits


async def run(embedder, interval=240, stop_after=3):
    sleep, waits = sleeper(stop_after)
    with pytest.raises(asyncio.CancelledError):
        await keep_embedding_warm(embedder, interval, FakeSwitch(), sleep=sleep)
    return waits


@pytest.mark.parametrize("value", [None, "", "  ", "0"])
def test_keep_warm_is_off_by_default(value):
    env = {} if value is None else {"AI_SEARCH_KEEP_WARM_SECONDS": value}
    assert keep_warm_seconds(env) is None


def test_keep_warm_reads_the_interval():
    assert keep_warm_seconds({"AI_SEARCH_KEEP_WARM_SECONDS": "240"}) == 240
    assert keep_warm_seconds({"AI_SEARCH_KEEP_WARM_SECONDS": " 30 "}) == 30


@pytest.mark.parametrize("value", ["soon", "-5", "10", "nan", "inf"])
def test_a_wrong_interval_stops_the_start_with_the_name_of_the_variable(value):
    # Under 30 seconds is a mistake: the request would run all the time.
    with pytest.raises(ValueError, match="AI_SEARCH_KEEP_WARM_SECONDS"):
        keep_warm_seconds({"AI_SEARCH_KEEP_WARM_SECONDS": value})


async def test_one_request_at_the_start_and_one_after_each_interval():
    embedder = Embedder()
    waits = await run(embedder, interval=240, stop_after=3)

    assert waits == [240, 240, 240]
    assert len(embedder.calls) == 3  # at the start, then after the first and the second wait
    # A fixed text with no personal data, as a document, under its own feature name.
    assert set(map(str, embedder.calls)) == {str(([WARM_UP_TEXT], "document", "ai_search_warm_up"))}


async def test_a_failed_request_is_logged_once_and_the_loop_goes_on(caplog):
    down = AIProviderError("cannot reach http://127.0.0.1:11434/v1/embeddings", retryable=True)
    embedder = Embedder([down, down, AITimeoutError("embedding call took longer than 60 s"), None])
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await run(embedder, stop_after=5)

    assert len(embedder.calls) == 5  # the loop did not stop at a failure
    lines = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    failed = [line for line in lines if "not warm" in line]
    assert len(failed) == 1 and "AIProviderError" in failed[0]  # not one line for each try
    assert sum("is warm" in line for line in lines) == 1  # the recovery, once


async def test_warm_up_reads_the_switch_before_each_tick():
    embedder = Embedder()
    switch = AsyncMock()
    switch.is_on.side_effect = [False, OSError("database unavailable"), True, False]
    sleep, waits = sleeper(4)
    with pytest.raises(asyncio.CancelledError):
        await keep_embedding_warm(embedder, 240, switch, sleep=sleep)

    assert waits == [240] * 4
    assert [call.args for call in switch.is_on.await_args_list] == [("ai_search",)] * 4
    assert len(embedder.calls) == 1


async def test_an_unexpected_error_does_not_end_the_loop_and_shows_only_its_kind(caplog):
    embedder = Embedder([RuntimeError("PRIVATE detail"), None])
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await run(embedder, stop_after=2)

    assert len(embedder.calls) == 2
    assert "RuntimeError" in caplog.text and "PRIVATE" not in caplog.text


def application_state():
    return SimpleNamespace(background_jobs=[], profile_runtime=None)


def test_the_application_starts_the_loop_only_with_the_setting(monkeypatch):
    monkeypatch.delenv("AI_SEARCH_KEEP_WARM_SECONDS", raising=False)
    off = application_state()
    build_ai_search(off, MagicMock(), MagicMock())
    assert off.background_jobs == []

    monkeypatch.setenv("AI_SEARCH_KEEP_WARM_SECONDS", "240")
    on = application_state()
    build_ai_search(on, MagicMock(), MagicMock())
    assert len(on.background_jobs) == 1

    # A test that gives its own ranker has scripted models: nothing to keep warm.
    scripted = application_state()
    build_ai_search(scripted, MagicMock(), MagicMock(), ranker=MagicMock())
    assert scripted.background_jobs == []


async def test_the_job_of_the_application_sends_the_request_to_the_embedding_server(monkeypatch):
    """The job with the real embedding client and an offline transport as the server."""
    import httpx

    from app.ai import embeddings

    seen = []

    def server(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        vector = [0.0] * 1024
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": vector}], "usage": {}})

    real_client = httpx.AsyncClient

    def offline_client(*args, **kwargs):
        return real_client(transport=httpx.MockTransport(server))

    monkeypatch.setattr(embeddings.httpx, "AsyncClient", offline_client)
    monkeypatch.setenv("AI_SEARCH_KEEP_WARM_SECONDS", "240")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://embedding.test/v1")
    monkeypatch.setenv("EMBEDDING_TIMEOUT_SECONDS", "4")
    monkeypatch.setattr(
        "app.ai_search.runtime.SettingsSnapshots.read_settings",
        AsyncMock(return_value={"ai_feature.ai_search": True}),
    )
    state = application_state()
    build_ai_search(state, MagicMock(), MagicMock())

    job = asyncio.create_task(state.background_jobs[0]())
    for _ in range(50):
        if seen:
            break
        await asyncio.sleep(0.01)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job

    assert [str(r.url) for r in seen] == ["http://embedding.test/v1/embeddings"]


def test_the_warm_up_request_has_its_own_long_limit_and_the_search_keeps_the_short_one():
    from app.ai.config import AISettings
    from app.ai_search.runtime import WARM_UP_LIMIT_S, warm_embedding_client

    settings = AISettings.from_env({"EMBEDDING_TIMEOUT_SECONDS": "4"})
    client = warm_embedding_client(settings)

    assert client.timeout_s == WARM_UP_LIMIT_S == 60
    assert client.backend.settings.embedding_timeout_s == WARM_UP_LIMIT_S
    assert settings.embedding_timeout_s == 4  # the settings of the search did not change
