"""WBS-10.1: knowledge search (FR-52). In-memory posts and a stub embedding backend."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from ai_search_fakes import FakeSwitch

from app.ai.embeddings import EmbeddingBatch, EmbeddingClient
from app.ai.errors import AIProviderError
from app.ai.testing import FakeEmbedder
from app.knowledge_search.models import Hit, content_hash, indexed_text
from app.knowledge_search.repository import InMemoryKnowledgeSearchRepository
from app.knowledge_search.service import (
    INSTRUCTION,
    MAX_DISTANCE,
    QUERY_TIMEOUT_S,
    KnowledgeSearchService,
    excerpt,
    fuse,
    search_terms,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
BOARD = uuid4()
# Each topic is one axis: texts about the same topic get the same direction.
TOPICS = ["deadline", "gpa", "housing", "visa"]
SYNONYMS = {"due": "deadline", "closes": "deadline", "grades": "gpa", "dorm": "housing"}


class TopicEmbedder:
    """Embeds a text as the topics it mentions (with a few synonyms), so related texts are
    close even when they share no word."""

    model = "topic-embedder"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> EmbeddingBatch:
        self.calls.append(texts)
        if self.fail:
            raise AIProviderError("down", retryable=True)
        return EmbeddingBatch([self._vector(t) for t in texts], 1)

    def _vector(self, text: str) -> list[float]:
        words = text.split("Query: ")[-1].casefold().replace("?", " ").split()
        topics = {SYNONYMS.get(w, w) for w in words}
        return [1.0 if t in topics else 0.0 for t in TOPICS] + [0.01] * 1020


def make(*, fail=False, embeddings=True):
    repo = InMemoryKnowledgeSearchRepository()
    backend = TopicEmbedder(fail=fail)
    client = EmbeddingClient(backend, on_usage=lambda usage: None) if embeddings else None
    return (
        repo,
        backend,
        KnowledgeSearchService(repo, client, switch=FakeSwitch(), clock=lambda: NOW),
    )


async def test_missing_or_unavailable_policy_preserves_full_text_without_provider_calls():
    repo, backend, service = make()
    post_id = ask(repo, "Housing", "Housing applications opened")

    class UnavailableSwitch:
        async def is_on(self, _feature):
            raise OSError("settings unavailable")

    for switch in (None, FakeSwitch(False), UnavailableSwitch()):
        service.switch = switch
        result = await service.search("Housing")
        assert result.mode == "full_text"
        assert [item.post_id for item in result.snippets] == [post_id]
        assert await service.index_pending() == 0
    assert not backend.calls


async def test_disabling_during_an_index_batch_stops_the_next_batch():
    repo, _, _ = make()
    ask(repo, "Housing", "Housing applications opened")
    ask(repo, "Deadlines", "Application deadline")
    switch = FakeSwitch()

    class DisablingEmbedder(TopicEmbedder):
        async def embed(self, texts):
            result = await super().embed(texts)
            switch.on = False
            return result

    backend = DisablingEmbedder()
    service = KnowledgeSearchService(repo, EmbeddingClient(backend), switch=switch)
    assert await service.index_all(batch_size=1) == 1
    assert len(backend.calls) == 1
    switch.on = True
    assert await service.index_all(batch_size=1) == 1
    assert len(backend.calls) == 2


def ask(repo, title, body, **kw):
    post_id = uuid4()
    repo.add_post(post_id, BOARD, "question", body, title=title, **kw)
    return post_id


def reply(repo, parent_id, body):
    post_id = uuid4()
    repo.add_post(post_id, BOARD, "reply", body, parent_id=parent_id)
    return post_id


# ---- pieces ----------------------------------------------------------------------------


def test_search_terms_drop_stopwords_and_repeats():
    assert search_terms("When is the deadline? The DEADLINE için başvuru") == [
        "deadline",
        "başvuru",
    ]


def test_fuse_prefers_posts_found_by_both_searches():
    a, b, c = uuid4(), uuid4(), uuid4()
    assert fuse([Hit(a), Hit(b)], [Hit(c), Hit(b)]) == [b, a, c]


def test_excerpt_keeps_short_bodies_and_cuts_long_ones_around_the_term():
    assert excerpt("Short  body.", ["x"]) == "Short body."
    body = "word " * 100 + "the deadline is 15 January " + "word " * 100
    cut = excerpt(body, ["deadline"], size=80)
    assert "deadline is 15 January" in cut
    assert cut.startswith("…") and cut.endswith("…")
    assert len(cut) <= 82


def test_indexed_text_gives_a_reply_its_threads_title():
    assert indexed_text("Deadline?", "15 January.") == "Deadline?\n\n15 January."
    assert indexed_text(None, "15 January.") == "15 January."


# ---- search ----------------------------------------------------------------------------


async def test_hybrid_search_finds_an_answer_that_shares_no_word_with_the_question():
    repo, backend, service = make()
    question = ask(repo, "Application timing", "When is it due for the lab?")
    answer = reply(repo, question, "It closes on 15 January.")
    ask(repo, "Dorm options", "Is there dorm housing?")
    await service.index_all()

    result = await service.search("deadline")

    assert result.mode == "hybrid"
    assert result.answer_found
    assert {s.post_id for s in result.snippets} >= {question, answer}
    [snip] = [s for s in result.snippets if s.post_id == answer]
    assert snip.thread_id == question
    assert snip.thread_title == "Application timing"
    assert snip.link == f"/posts/{question}#post-{answer}"
    assert backend.calls[-1] == [f"Instruct: {INSTRUCTION}\nQuery: deadline"]


async def test_unrelated_vectors_are_not_shown():
    repo, _, service = make()
    ask(repo, "Dorm options", "Is there dorm housing?")
    await service.index_all()
    nearest = await repo.nearest(TopicEmbedder()._vector("visa"), "topic-embedder", 5)
    assert all(h.distance > MAX_DISTANCE for h in nearest)

    result = await service.search("visa")

    assert result.snippets == []
    assert result.answer_found is False


async def test_when_the_embedding_call_fails_full_text_answers():
    repo, _, service = make(fail=True)
    post = ask(repo, "GPA limit", "Is a GPA of 2.8 enough?")

    result = await service.search("minimum gpa")

    assert result.mode == "full_text"
    assert [s.post_id for s in result.snippets] == [post]


async def test_the_question_gets_4_seconds_even_when_the_client_allows_more():
    """Review of #111 (Ahmed): EMBEDDING_TIMEOUT_SECONDS is 30 s in .env.example, for the
    indexer and local models; the search still falls back after its own limit (NFR-17)."""
    repo = InMemoryKnowledgeSearchRepository()
    post = ask(repo, "GPA limit", "Is a GPA of 2.8 enough?")
    slow = EmbeddingClient(FakeEmbedder(delay_s=5), timeout_s=30, on_usage=lambda usage: None)
    service = KnowledgeSearchService(repo, slow, switch=FakeSwitch(), query_timeout_s=0.05)

    result = await service.search("gpa")

    assert (result.mode, [s.post_id for s in result.snippets]) == ("full_text", [post])
    assert QUERY_TIMEOUT_S == 4


async def test_without_an_embedding_client_full_text_answers():
    repo, _, service = make(embeddings=False)
    post = ask(repo, "GPA limit", "Is a GPA of 2.8 enough?")
    result = await service.search("gpa")
    assert (result.mode, [s.post_id for s in result.snippets]) == ("full_text", [post])
    assert await service.index_pending() == 0


async def test_hidden_posts_are_never_returned():
    repo, _, service = make()
    post = ask(repo, "GPA limit", "Is a GPA of 2.8 enough?")
    await service.index_all()
    repo.posts[post].visibility = "hidden"
    assert (await service.search("gpa")).snippets == []


async def test_a_visible_reply_under_a_hidden_thread_is_not_returned_or_indexed():
    """Review of #111 (Amr): the board does not show a hidden thread's replies either."""
    repo, _, service = make()
    question = ask(repo, "GPA limit", "Is a GPA of 2.8 enough?")
    answer = reply(repo, question, "Yes, 2.5 is the gpa limit.")
    repo.posts[question].visibility = "hidden"
    assert await service.index_all() == 0
    assert (await service.search("gpa")).snippets == []
    repo.posts[question].visibility = "visible"
    assert await service.index_all() == 2
    assert {s.post_id for s in (await service.search("gpa")).snippets} == {question, answer}


async def test_limit_caps_the_snippets():
    repo, _, service = make(embeddings=False)
    for n in range(4):
        ask(repo, f"GPA {n}", "gpa question")
    assert len((await service.search("gpa", limit=2)).snippets) == 2


# ---- indexing --------------------------------------------------------------------------


async def test_indexing_embeds_new_and_changed_posts_only():
    repo, backend, service = make()
    post = ask(repo, "GPA limit", "Is 2.8 enough?")
    assert await service.index_all() == 1
    assert await service.index_all() == 0
    repo.posts[post].body = "Is 3.0 enough?"
    assert await service.index_all() == 1
    stored_hash, _ = repo.embeddings[(post, "topic-embedder")]
    assert stored_hash == content_hash("GPA limit\n\nIs 3.0 enough?")
    assert all(not call[0].startswith("Instruct:") for call in backend.calls)


async def test_indexing_works_in_batches():
    repo, backend, service = make()
    for n in range(5):
        ask(repo, f"Q{n}", "body")
    assert await service.index_all(batch_size=2) == 5
    assert [len(c) for c in backend.calls] == [2, 2, 1]


async def test_a_failed_embedding_call_leaves_the_posts_pending():
    repo, backend, service = make()
    ask(repo, "GPA limit", "Is 2.8 enough?")
    backend.fail = True
    assert await service.index_all() == 0
    backend.fail = False
    assert await service.index_all() == 1


@pytest.mark.parametrize("question", ["the of and", "???"])
async def test_a_question_without_search_words_still_answers(question):
    repo, _, service = make(embeddings=False)
    ask(repo, "GPA limit", "Is 2.8 enough?")
    result = await service.search(question)
    assert result.snippets == [] and result.mode == "full_text"


# ---- privacy and freshness (review of #111) ----------------------------------------------


async def test_contact_data_never_reaches_the_embedding_provider():
    """NFR-07: synthetic markers in a post and in a question are removed before the call; the
    stored hash is still the hash of the post's own text, so an edit is still noticed."""
    repo, backend, service = make()
    post = ask(repo, "Lab contact", "Write to ali.test@example.com or call +90 532 123 45 67.")
    await service.index_all()
    await service.search("is the deadline still on? mail me: zeynep.test@example.com")

    sent = " ".join(text for call in backend.calls for text in call)
    assert "example.com" not in sent and "532 123" not in sent
    assert sent.count("[removed]") == 3
    stored_hash, _ = repo.embeddings[(post, "topic-embedder")]
    assert stored_hash == content_hash(
        "Lab contact\n\nWrite to ali.test@example.com or call +90 532 123 45 67."
    )


async def test_an_edited_post_is_not_found_by_its_old_vector_before_reindexing():
    """FR-52: the deadline post becomes a housing post; until the indexer runs, a deadline
    question must not return it through its old vector."""
    repo, _, service = make()
    post = ask(repo, "Timing", "It closes on 15 January.")
    await service.index_all()
    assert post in {s.post_id for s in (await service.search("due")).snippets}

    repo.posts[post].body = "Is there a dorm for students?"  # edited, not yet reindexed
    assert post not in {s.post_id for s in (await service.search("due")).snippets}

    await service.index_all()  # the new text is embedded
    assert post not in {s.post_id for s in (await service.search("due")).snippets}
    assert post in {s.post_id for s in (await service.search("housing")).snippets}


class EditingEmbedder(TopicEmbedder):
    """Changes the source while the embedding call runs, as a user or moderator could."""

    def __init__(self, change) -> None:
        super().__init__()
        self.change = change

    async def embed(self, texts):
        batch = await super().embed(texts)
        if self.change is not None:
            self.change()
            self.change = None
        return batch


@pytest.mark.parametrize("what", ["edited", "hidden"])
async def test_an_embedding_is_not_saved_for_a_post_that_changed_during_the_call(what):
    repo = InMemoryKnowledgeSearchRepository()
    post = ask(repo, "Timing", "It closes on 15 January.")

    def change():
        if what == "edited":
            repo.posts[post].body = "Is there a dorm for students?"
        else:
            repo.posts[post].visibility = "hidden"

    backend = EditingEmbedder(change)
    service = KnowledgeSearchService(
        repo, EmbeddingClient(backend, on_usage=lambda u: None), switch=FakeSwitch()
    )

    assert await service.index_pending() == 0
    assert (post, "topic-embedder") not in repo.embeddings
    if what == "edited":  # pending again, with its new text
        assert await service.index_all() == 1
        stored_hash, _ = repo.embeddings[(post, "topic-embedder")]
        assert stored_hash == content_hash("Timing\n\nIs there a dorm for students?")
    else:
        assert await service.index_all() == 0
