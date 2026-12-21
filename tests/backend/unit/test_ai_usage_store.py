"""The AI usage records for the admin dashboard (#231): the recorder, the background job and
the reader, with a store in memory. The SQL is tested in integration/test_ai_usage_storage.py.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel

from app.ai import LLMGateway
from app.ai.embeddings import EmbeddingClient
from app.ai.testing import FakeEmbedder, FakeLLM
from app.ai.usage import Usage, UsageRecorder, log_usage, recorder
from app.ai.usage_store import KEEP, WINDOW, flush_usage, store_usage, usage_reader

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def usage(feature="chatbot", ok=True) -> Usage:
    return Usage(feature, "llm", "fake-llm", 10, 5, 1, 0.5, ok)


class MemoryStore:
    def __init__(self, fail=False):
        self.rows: list[tuple[datetime, Usage]] = []
        self.fail = fail
        self.forget_before: list[datetime] = []

    async def write(self, records, *, forget_before):
        if self.fail:
            raise ConnectionError("database is down")
        self.rows.extend(records)
        self.forget_before.append(forget_before)

    async def read(self, starts_at, ends_at):
        return [u for at, u in self.rows if starts_at <= at < ends_at]


class Answer(BaseModel):
    text: str


def test_the_recorder_keeps_nothing_while_no_store_runs():
    pending = UsageRecorder()
    pending.add(usage())
    assert pending.take() == []


def test_the_recorder_keeps_records_while_a_store_runs_and_drops_them_after():
    pending = UsageRecorder()
    pending.start()
    pending.add(usage("a"))
    pending.add(usage("b"))
    assert [u.feature for _, u in pending.take()] == ["a", "b"]
    pending.add(usage("c"))
    pending.stop()
    assert pending.take() == []


def test_a_full_recorder_drops_the_oldest_records():
    pending = UsageRecorder(limit=2)
    pending.start()
    for feature in "abc":
        pending.add(usage(feature))
    assert [u.feature for _, u in pending.take()] == ["b", "c"]


def test_records_put_back_keep_their_order_and_newer_records_win_the_room():
    pending = UsageRecorder(limit=3)
    pending.start()
    pending.add(usage("old1"))
    pending.add(usage("old2"))
    failed = pending.take()
    pending.add(usage("new1"))
    pending.add(usage("new2"))
    pending.put_back(failed)
    # Room for one: the newest of the failed records stays, before the new ones.
    assert [u.feature for _, u in pending.take()] == ["old2", "new1", "new2"]


def test_log_usage_hands_the_record_to_the_recorder():
    recorder.start()
    try:
        log_usage(usage("cv_summary"))
        assert [u.feature for _, u in recorder.take()] == ["cv_summary"]
    finally:
        recorder.stop()


async def test_the_gateways_report_their_calls_to_the_recorder_by_default():
    recorder.start()
    try:
        gateway = LLMGateway(FakeLLM(['{"text": "hi"}']))
        await gateway.call("question", Answer, feature="chatbot")
        client = EmbeddingClient(FakeEmbedder())
        await client.embed(["robotics"], kind="query", feature="discovery")
        records = [u for _, u in recorder.take()]
    finally:
        recorder.stop()
    assert [(u.feature, u.kind, u.ok) for u in records] == [
        ("chatbot", "llm", True),
        ("discovery", "embedding", True),
    ]
    assert records[0].prompt_tokens == 10 and records[0].completion_tokens == 5


async def test_a_flush_writes_the_waiting_records_and_forgets_old_rows():
    pending = UsageRecorder()
    pending.start()
    pending.add(usage("a"))
    pending.add(usage("b"))
    store = MemoryStore()

    assert await flush_usage(store, pending, now=lambda: NOW) == 2
    assert [u.feature for _, u in store.rows] == ["a", "b"]
    assert store.forget_before == [NOW - KEEP]
    assert await flush_usage(store, pending, now=lambda: NOW) == 0  # nothing waits


async def test_a_failed_flush_keeps_the_records_and_logs_only_the_error_type(caplog):
    pending = UsageRecorder()
    pending.start()
    pending.add(usage("a"))
    store = MemoryStore(fail=True)

    assert await flush_usage(store, pending) == 0
    assert "ConnectionError" in caplog.text and "database is down" not in caplog.text
    store.fail = False
    assert await flush_usage(store, pending) == 1
    assert [u.feature for _, u in store.rows] == ["a"]


async def test_the_job_writes_each_round_and_once_more_when_it_stops():
    pending = UsageRecorder()
    store = MemoryStore()
    job = asyncio.create_task(store_usage(store, pending, interval_s=0.01))
    await asyncio.sleep(0)  # the job starts the recorder
    pending.add(usage("first"))
    for _ in range(100):
        if store.rows:
            break
        await asyncio.sleep(0.01)
    pending.add(usage("last"))
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job

    assert [u.feature for _, u in store.rows] == ["first", "last"]
    assert not pending.on


async def test_the_reader_returns_the_records_of_the_last_30_days():
    store = MemoryStore()
    store.rows = [
        (NOW - WINDOW - timedelta(seconds=1), usage("too_old")),
        (NOW - timedelta(days=1), usage("chatbot")),
        (NOW - timedelta(hours=1), usage("ai_search", ok=False)),
    ]
    window = await usage_reader(store, now=lambda: NOW)()

    assert (window.starts_at, window.ends_at) == (NOW - WINDOW, NOW)
    assert [(u.feature, u.ok) for u in window.records] == [
        ("chatbot", True),
        ("ai_search", False),
    ]
