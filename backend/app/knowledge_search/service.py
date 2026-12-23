"""Knowledge search over the boards (WBS-10.1, FR-52, US-44).

A question is searched two ways and the lists are merged with reciprocal rank fusion:

- vector search: the question is embedded (4 s limit, NFR-17) and compared with the stored
  embeddings of the posts (pgvector, cosine distance);
- full-text search: the words of the question are looked up in the posts (PostgreSQL).

When semantic search is off, unavailable or times out, the answer
comes from the full-text search alone and says so (``mode="full_text"``, FR-52). The answer
is a list of snippets that each link to their post; an empty list means no answer was found.
"""

import asyncio
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.ai.embeddings import EmbeddingClient
from app.ai.errors import AIError
from app.ai_search.ports import FeatureSwitch
from app.knowledge_search.models import Hit, Mode, PostView, SearchResult, Snippet
from app.knowledge_search.repository import KnowledgeSearchRepository
from app.redaction import remove_contacts

FEATURE = "knowledge_search"
INSTRUCTION = (
    "Given a student's question, retrieve forum posts that answer it or discuss the same topic"
)
# Vector hits farther than this are not related enough to show (cosine distance, 0..2).
MAX_DISTANCE = 0.6
# The question's embedding call counts as failed after 4 s (NFR-17), whatever the embedding
# client's own limit is: EMBEDDING_TIMEOUT_SECONDS can be longer for the indexer and local
# models (review of #111).
QUERY_TIMEOUT_S = 4.0
# Reciprocal rank fusion constant (Cormack et al., 2009).
RRF_K = 60
CANDIDATES = 20
EXCERPT_CHARS = 240

# Words that match almost every post; they are not searched for. English and Turkish.
_STOPWORDS_TEXT = """
    a an and are as at be by can do does for from how i if in is it me my of on or so
    that the this to was what when where which who why will with you your
    ve ile bir bu şu da de mi mı mu mü ne nasıl için gibi daha çok var yok ben sen
"""
STOPWORDS = frozenset(_STOPWORDS_TEXT.split())


def search_terms(question: str) -> list[str]:
    """The distinct words of the question, lower case, without stopwords, in order."""
    terms: list[str] = []
    for word in re.findall(r"\w+", question.casefold()):
        if word not in STOPWORDS and word not in terms:
            terms.append(word)
    return terms


def fuse(*rankings: Sequence[Hit], k: int = RRF_K) -> list[UUID]:
    """Reciprocal rank fusion: a post's score is the sum of 1 / (k + rank) over the lists."""
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for position, hit in enumerate(ranking, start=1):
            scores[hit.post_id] = scores.get(hit.post_id, 0.0) + 1 / (k + position)
    # Stable on ties: the order in which the posts were first seen.
    return sorted(scores, key=lambda post_id: -scores[post_id])


def excerpt(body: str, terms: Sequence[str], size: int = EXCERPT_CHARS) -> str:
    """About ``size`` characters of ``body`` around the first searched word, on word ends."""
    text = " ".join(body.split())
    if len(text) <= size:
        return text
    folded = text.casefold()
    first = min(
        (m.start() for t in terms if (m := re.search(rf"\b{re.escape(t)}\b", folded))),
        default=0,
    )
    start = max(0, min(first - size // 4, len(text) - size))
    end = start + size
    if start > 0 and (space := text.find(" ", start, end)) != -1:
        start = space + 1
    if end < len(text) and (space := text.rfind(" ", start, end)) > start:
        end = space
    return ("…" if start > 0 else "") + text[start:end].strip() + ("…" if end < len(text) else "")


def snippet(view: PostView, terms: Sequence[str]) -> Snippet:
    return Snippet(
        post_id=view.post_id,
        thread_id=view.thread_id,
        board_id=view.board_id,
        kind=view.kind,
        thread_title=view.thread_title,
        excerpt=excerpt(view.body, terms),
        link=f"/posts/{view.thread_id}#post-{view.post_id}",
    )


class KnowledgeSearchService:
    def __init__(
        self,
        repository: KnowledgeSearchRepository,
        embeddings: EmbeddingClient | None,
        *,
        switch: FeatureSwitch | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        query_timeout_s: float = QUERY_TIMEOUT_S,
    ) -> None:
        self.repository = repository
        self.embeddings = embeddings
        self.switch = switch
        self.clock = clock
        self.query_timeout_s = query_timeout_s

    @property
    def model(self) -> str | None:
        return self.embeddings.backend.model if self.embeddings else None

    async def search(self, question: str, limit: int = 5) -> SearchResult:
        terms = search_terms(question)
        vector = await self._embed_question(question)
        mode: Mode = "full_text" if vector is None else "hybrid"
        async with self.repository.transaction():
            lexical = await self.repository.full_text(terms, CANDIDATES)
            semantic: list[Hit] = []
            if vector is not None and self.model is not None:
                nearest = await self.repository.nearest(vector, self.model, CANDIDATES)
                semantic = [h for h in nearest if (h.distance or 0) <= MAX_DISTANCE]
            post_ids = fuse(semantic, lexical)[:limit]
            views = await self.repository.views(post_ids)
        snippets = [snippet(views[p], terms) for p in post_ids if p in views]
        return SearchResult(snippets, mode)

    async def _semantic_enabled(self) -> bool:
        # Settings failure must keep remote processing off and lexical search available.
        try:
            return self.switch is not None and await self.switch.is_on(FEATURE) is True
        except (SQLAlchemyError, OSError):
            return False

    async def _embed_question(self, question: str) -> list[float] | None:
        if self.embeddings is None or not await self._semantic_enabled():
            return None
        try:
            async with asyncio.timeout(self.query_timeout_s):
                # Only the provider gets the redacted text (NFR-07); the full-text search
                # runs in our database and uses the question as written.
                [vector] = await self.embeddings.embed(
                    [remove_contacts(question)],
                    kind="query",
                    feature=FEATURE,
                    instruction=INSTRUCTION,
                )
        except (AIError, TimeoutError):
            # FR-52, MC-12: the full-text search still answers. The client logged the call.
            return None
        return vector

    async def index_pending(self, batch_size: int = 32) -> int:
        """Embeds one batch of new or changed posts; returns how many embeddings were saved.

        Stops without saving when the embedding call fails: the same posts stay pending and
        the next run tries them again.
        """
        _, saved = await self._index_batch(batch_size)
        return saved

    async def index_all(self, batch_size: int = 32) -> int:
        """Indexes batches until a batch is not full or a call fails; returns the saved count."""
        total = 0
        while True:
            read, saved = await self._index_batch(batch_size)
            total += saved
            if read < batch_size or saved == 0:
                return total

    async def _index_batch(self, batch_size: int) -> tuple[int, int]:
        """(posts read, embeddings saved) of one batch."""
        if self.embeddings is None or self.model is None or not await self._semantic_enabled():
            return 0, 0
        async with self.repository.transaction():
            pending = await self.repository.pending_posts(self.model, batch_size)
        if not pending or not await self._semantic_enabled():
            return 0, 0
        try:
            # Contact data never leaves for the provider (NFR-07). The content hash stays the
            # hash of the post's own text, so an edit is still noticed.
            vectors = await self.embeddings.embed(
                [remove_contacts(p.text) for p in pending], kind="document", feature=FEATURE
            )
        except AIError:
            return len(pending), 0
        at = self.clock()
        saved = 0
        async with self.repository.transaction():
            for post, vector in zip(pending, vectors, strict=True):
                # Not saved when the post was edited, hidden or deleted meanwhile; an edited
                # post is pending again with its new text.
                saved += await self.repository.save_embedding(post, self.model, vector, at)
        return len(pending), saved
