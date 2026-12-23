"""PostgreSQL storage of the knowledge search (WBS-10.1): migration 010 and the SQL repository.
How to run: see test_opportunity_storage.py."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from ai_search_fakes import FakeSwitch
from fastapi.testclient import TestClient
from postgres import add_user, alembic, drop_database, new_database, query, requires_postgres, url

from app.admin.service import AdminSettingsService
from app.admin.storage import AdminStore
from app.ai.embeddings import EmbeddingBatch, EmbeddingClient
from app.ai_search.runtime import build_ai_search, keep_embedding_warm
from app.auth.current_user import CurrentUser
from app.boards.db_repository import SqlBoardRepository
from app.boards.models import Board, Post
from app.db import Database, create_engine, session_factory
from app.knowledge_search import indexer
from app.knowledge_search.db_repository import SqlKnowledgeSearchRepository
from app.knowledge_search.models import content_hash, indexed_text
from app.knowledge_search.service import KnowledgeSearchService
from app.main import create_app

pytestmark = requires_postgres

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
TOPICS = ["deadline", "gpa", "housing"]
SYNONYMS = {"due": "deadline", "closes": "deadline"}


class TopicEmbedder:
    """Texts about the same topic get the same direction, even without a shared word."""

    model = "topic-embedder"

    async def embed(self, texts: list[str]) -> EmbeddingBatch:
        return EmbeddingBatch([self._vector(t) for t in texts], 1)

    def _vector(self, text: str) -> list[float]:
        words = text.split("Query: ")[-1].casefold().replace("?", " ").replace(".", " ").split()
        topics = {SYNONYMS.get(w, w) for w in words}
        return [1.0 if t in topics else 0.0 for t in TOPICS] + [0.01] * 1021


@pytest.fixture(scope="module")
def database():
    name = new_database()
    yield name
    drop_database(name)


@pytest.fixture
async def engine(database):
    engine = create_engine(url(database))
    yield engine
    await engine.dispose()


@pytest.fixture
def database_(engine):
    return Database(engine)


@pytest.fixture
def service(database_):
    client = EmbeddingClient(TopicEmbedder(), on_usage=lambda usage: None)
    return KnowledgeSearchService(
        SqlKnowledgeSearchRepository(database_), client, switch=FakeSwitch()
    )


@pytest.fixture
async def thread(database, database_):
    """A new board with a question and its answer; returns (board, question, answer). The
    posts are deleted afterwards, so each test searches only its own thread."""
    author = uuid4()
    add_user(database, author, role="student")
    boards = SqlBoardRepository(database_)
    board = Board(
        id=uuid4(), scope="institution", institution_id=uuid4(), opportunity_id=None, created_at=NOW
    )
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", board.institution_id)

    def post(parent=None, **kw):
        kind = "reply" if parent else "question"
        return Post(
            **{
                "id": uuid4(),
                "board_id": board.id,
                "author_id": author,
                "author_role": "student",
                "parent_id": parent,
                "kind": kind,
                "question_state": "open" if kind == "question" else None,
                "title": None if parent else "Application timing",
                "body": "When is it due for the lab?",
                "visibility": "visible",
                "created_at": NOW,
                "updated_at": NOW,
            }
            | kw
        )

    question = post()
    answer = post(question.id, body="It closes on 15 January, ünlü İTÜ rules apply.")
    async with database_.transaction():
        await boards.add_board_if_missing(board)
        await boards.add_post(question)
        await boards.add_post(answer)
    yield board, question, answer
    query(database, "DELETE FROM posts WHERE board_id = $1 AND parent_id IS NOT NULL", board.id)
    query(database, "DELETE FROM posts WHERE board_id = $1", board.id)


def stored(database, post_id):
    return query(
        database,
        "SELECT content_hash FROM post_embeddings WHERE post_id = $1 AND embedding_model = $2",
        post_id,
        "topic-embedder",
    )


async def test_the_sql_hash_is_the_python_hash(database, service, thread):
    _, question, answer = thread
    await service.index_all()
    for post, title in [(question, question.title), (answer, question.title)]:
        [row] = stored(database, post.id)
        assert row["content_hash"] == content_hash(indexed_text(title, post.body))
    # Nothing is pending afterwards, so the hashes agree (no endless re-embedding).
    assert await service.index_pending() == 0


async def test_a_changed_post_is_embedded_again(database, service, thread):
    _, question, _ = thread
    await service.index_all()
    query(database, "UPDATE posts SET body = 'Is there housing?' WHERE id = $1", question.id)
    assert await service.index_all() == 1
    [row] = stored(database, question.id)
    assert row["content_hash"] == content_hash(indexed_text(question.title, "Is there housing?"))


async def test_hybrid_search_finds_the_answer_by_meaning_and_links_it(service, thread):
    board, question, answer = thread
    await service.index_all()

    result = await service.search("deadline")

    assert result.mode == "hybrid"
    found = {s.post_id: s for s in result.snippets}
    assert answer.id in found
    snip = found[answer.id]
    assert (snip.thread_id, snip.board_id, snip.kind) == (question.id, board.id, "reply")
    assert snip.thread_title == "Application timing"
    assert snip.link == f"/posts/{question.id}#post-{answer.id}"


async def test_full_text_search_matches_words_of_title_and_body(database_, thread):
    _, question, answer = thread
    service = KnowledgeSearchService(SqlKnowledgeSearchRepository(database_), None)
    result = await service.search("application January")
    assert result.mode == "full_text"
    assert {question.id, answer.id} <= {s.post_id for s in result.snippets}


async def test_hidden_posts_are_not_found_or_indexed(database, service, thread):
    _, _, answer = thread
    query(database, "UPDATE posts SET visibility = 'hidden' WHERE id = $1", answer.id)
    await service.index_all()
    assert stored(database, answer.id) == []
    result = await service.search("closes January")
    assert answer.id not in {s.post_id for s in result.snippets}


async def test_a_visible_reply_under_a_hidden_thread_is_not_found(database, service, thread):
    """Review of #111 (Amr): the board does not show a hidden thread's replies either, so
    neither the search (vector or full text) nor the indexer may use them."""
    _, question, answer = thread
    await service.index_all()  # indexed while the thread was visible
    query(database, "UPDATE posts SET visibility = 'hidden' WHERE id = $1", question.id)
    for words in ["deadline", "closes January"]:  # by meaning, and by words
        result = await service.search(words)
        assert answer.id not in {s.post_id for s in result.snippets}
    query(database, "UPDATE posts SET body = 'It closes on 20 January.' WHERE id = $1", answer.id)
    assert await service.index_pending() == 0  # a changed reply under a hidden thread waits


async def test_deleting_a_post_deletes_its_embeddings(database, service, thread):
    _, _, answer = thread
    await service.index_all()
    query(database, "DELETE FROM posts WHERE id = $1", answer.id)
    assert stored(database, answer.id) == []


def test_the_endpoint_answers_from_postgresql(database, thread):
    _, _, answer = thread
    with TestClient(create_app(database_url=url(database))) as client:
        resp = client.get("/knowledge-search", params={"q": "January"})
    assert resp.status_code == 200, resp.text
    assert str(answer.id) in {i["post_id"] for i in resp.json()["items"]}


def test_migration_010_goes_down_and_up():
    name = new_database("010")
    try:
        alembic(name, "downgrade", "007")  # 010 follows 007 (#63)
        columns = query(
            name,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'posts' AND column_name = 'search_document'",
        )
        assert columns == []
        assert query(name, "SELECT to_regclass('post_embeddings') AS t")[0]["t"] is None
        alembic(name, "upgrade", "head")
    finally:
        drop_database(name)


async def test_an_embedding_needs_a_model_and_a_hash(database, thread):
    _, question, _ = thread
    vector = "[" + ",".join(["0.1"] * 1024) + "]"
    with pytest.raises(Exception, match="post_embeddings_model_nonblank"):
        query(
            database,
            "INSERT INTO post_embeddings (post_id, embedding_model, content_hash, embedding) "
            "VALUES ($1, ' ', 'h', $2::vector)",
            question.id,
            vector,
        )


# --- Privacy and freshness (review of #111) ---


async def test_an_edited_post_is_not_found_by_its_old_vector_on_postgresql(
    database, service, thread
):
    """The nearest-neighbour query uses a vector only while its hash matches the post's
    current text; the indexer then embeds the new text."""
    _, question, answer = thread
    await service.index_all()
    found = {s.post_id for s in (await service.search("deadline")).snippets}
    assert answer.id in found
    query(database, "UPDATE posts SET body = 'Is there housing?' WHERE id = $1", answer.id)
    found = {s.post_id for s in (await service.search("deadline")).snippets}
    assert answer.id not in found  # its old deadline vector is not used
    assert await service.index_all() == 1
    assert answer.id in {s.post_id for s in (await service.search("housing")).snippets}


class Recording(TopicEmbedder):
    def __init__(self, change=None):
        self.calls: list[list[str]] = []
        self.change = change

    async def embed(self, texts):
        self.calls.append(list(texts))
        batch = await super().embed(texts)
        if self.change is not None:
            change, self.change = self.change, None
            change()
        return batch


@pytest.mark.parametrize("what", ["edited", "hidden"])
async def test_an_embedding_is_not_saved_against_a_changed_post(database, database_, thread, what):
    _, question, answer = thread
    sql = {
        "edited": "UPDATE posts SET body = 'Is there housing?' WHERE id = $1",
        "hidden": "UPDATE posts SET visibility = 'hidden' WHERE id = $1",
    }[what]
    embedder = Recording(change=lambda: query(database, sql, answer.id))
    service = KnowledgeSearchService(
        SqlKnowledgeSearchRepository(database_),
        EmbeddingClient(embedder, on_usage=lambda usage: None),
        switch=FakeSwitch(),
    )
    assert await service.index_pending() == 1  # the question; the answer changed meanwhile
    assert stored(database, answer.id) == []
    expected = 1 if what == "edited" else 0  # an edited answer is pending again
    assert await service.index_all() == expected


async def test_contact_data_is_removed_before_the_provider_on_postgresql(
    database, database_, thread
):
    _, question, answer = thread
    query(
        database,
        "UPDATE posts SET body = 'Mail ali.test@example.com or call 0532 123 45 67.' WHERE id = $1",
        answer.id,
    )
    embedder = Recording()
    service = KnowledgeSearchService(
        SqlKnowledgeSearchRepository(database_),
        EmbeddingClient(embedder, on_usage=lambda usage: None),
        switch=FakeSwitch(),
    )
    await service.index_all()
    await service.search("deadline? write to zeynep.test@example.com")
    sent = " ".join(t for call in embedder.calls for t in call)
    assert "example.com" not in sent and "0532" not in sent
    [row] = stored(database, answer.id)  # the hash is of the post's own text
    assert row["content_hash"] == content_hash(
        indexed_text(question.title, "Mail ali.test@example.com or call 0532 123 45 67.")
    )


@pytest.fixture
def admin_settings(database, engine):
    admin = CurrentUser(uuid4(), "admin", True)
    add_user(database, admin.id, role="admin")
    sessions = session_factory(engine)

    async def update(feature, enabled):
        async with sessions() as session:
            await AdminSettingsService(AdminStore(session)).set_setting(
                admin, f"ai_feature.{feature}", enabled
            )

    return update


async def test_persisted_switch_controls_runtime_search_and_indexer_without_restart(
    database, thread, admin_settings, monkeypatch
):
    _, question, answer = thread
    embedder = Recording()
    client = EmbeddingClient(embedder, on_usage=lambda usage: None)
    monkeypatch.setattr("app.main.build_embedding_client", lambda: client)
    monkeypatch.setattr(indexer, "build_embedding_client", lambda: client)
    app = create_app(database_url=url(database), ai_ranker=MagicMock())
    async with app.router.lifespan_context(app):
        search = app.state.knowledge_search_service
        assert await indexer.run(url(database), 32) == 0
        lexical = await search.search("Application January")
        assert lexical.mode == "full_text"
        assert {question.id, answer.id} <= {item.post_id for item in lexical.snippets}
        assert not embedder.calls

        await admin_settings("knowledge_search", True)
        assert await indexer.run(url(database), 32) == 2
        hybrid = await search.search("deadline")
        assert hybrid.mode == "hybrid" and answer.id in {item.post_id for item in hybrid.snippets}
        calls = len(embedder.calls)

        await admin_settings("knowledge_search", False)
        query(database, "UPDATE posts SET body='New January deadline' WHERE id=$1", answer.id)
        assert await indexer.run(url(database), 32) == 0
        assert (await search.search("January")).mode == "full_text"
        assert len(embedder.calls) == calls

        await admin_settings("knowledge_search", True)
        assert await indexer.run(url(database), 32) == 1
        assert (await search.search("January")).mode == "hybrid"


async def test_warm_up_uses_live_persisted_ai_search_setting(engine, admin_settings):
    state = SimpleNamespace(background_jobs=[], profile_runtime=None)
    search = build_ai_search(state, session_factory(engine), MagicMock(), ranker=MagicMock())
    embedder = Recording()
    client = EmbeddingClient(embedder, on_usage=lambda usage: None)
    ticks = iter([True, False, None])
    snapshots = []

    async def advance(_interval):
        snapshots.append(len(embedder.calls))
        enabled = next(ticks)
        if enabled is None:
            raise asyncio.CancelledError
        await admin_settings("ai_search", enabled)

    with pytest.raises(asyncio.CancelledError):
        await keep_embedding_warm(client, 30, search.switch, sleep=advance)
    assert snapshots == [0, 1, 1]
