"""Where the knowledge search reads posts and keeps their embeddings (ADR-0003).

The posts belong to the boards (WBS-9.1); boards and knowledge search are one module of the
Design Specification (Section 4.3), and only the search writes ``post_embeddings``.
``SqlKnowledgeSearchRepository`` (``db_repository.py``) is the PostgreSQL version;
``InMemoryKnowledgeSearchRepository`` is for tests only.
"""

import math
import re
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.knowledge_search.models import Hit, PostText, PostView, content_hash, indexed_text


class KnowledgeSearchRepository(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def pending_posts(self, model: str, limit: int) -> list[PostText]:
        """Visible posts without an embedding of ``model``, or whose text changed since; the
        oldest first."""
        ...

    async def save_embedding(
        self, post: PostText, model: str, vector: Sequence[float], at: datetime
    ) -> None: ...

    async def nearest(self, vector: Sequence[float], model: str, limit: int) -> list[Hit]:
        """The visible posts closest to ``vector`` (cosine distance), closest first."""
        ...

    async def full_text(self, terms: Sequence[str], limit: int) -> list[Hit]:
        """Visible posts that contain any of ``terms``, best first."""
        ...

    async def views(self, post_ids: Sequence[UUID]) -> dict[UUID, PostView]: ...


@dataclass
class _Post:
    id: UUID
    board_id: UUID
    parent_id: UUID | None
    kind: str
    title: str | None
    body: str
    visibility: str = "visible"


class InMemoryKnowledgeSearchRepository:
    """For tests: posts are added with ``add_post``; the rules are those of the SQL version."""

    def __init__(self) -> None:
        self.posts: dict[UUID, _Post] = {}
        self.embeddings: dict[tuple[UUID, str], tuple[str, list[float]]] = {}

    def add_post(self, post_id, board_id, kind, body, *, title=None, parent_id=None) -> None:
        self.posts[post_id] = _Post(post_id, board_id, parent_id, kind, title, body)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        yield

    def _text(self, post: _Post) -> str:
        title = post.title if post.parent_id is None else self.posts[post.parent_id].title
        return indexed_text(title, post.body)

    def _visible(self):
        return [p for p in self.posts.values() if p.visibility == "visible"]

    async def pending_posts(self, model: str, limit: int) -> list[PostText]:
        pending = []
        for post in self._visible():
            text = self._text(post)
            stored = self.embeddings.get((post.id, model))
            if stored is None or stored[0] != content_hash(text):
                pending.append(PostText(post.id, text, content_hash(text)))
        return pending[:limit]

    async def save_embedding(self, post, model, vector, at) -> None:
        self.embeddings[(post.post_id, model)] = (post.content_hash, list(vector))

    async def nearest(self, vector, model, limit) -> list[Hit]:
        hits = []
        for post in self._visible():
            stored = self.embeddings.get((post.id, model))
            if stored is not None:
                hits.append(Hit(post.id, distance=1 - _cosine(vector, stored[1])))
        return sorted(hits, key=lambda h: h.distance)[:limit]

    async def full_text(self, terms, limit) -> list[Hit]:
        wanted = set(terms)
        hits = []
        for post in self._visible():
            words = set(re.findall(r"\w+", f"{post.title or ''} {post.body}".casefold()))
            matched = len(wanted & words)
            if matched:
                hits.append(Hit(post.id, rank=float(matched)))
        return sorted(hits, key=lambda h: -h.rank)[:limit]

    async def views(self, post_ids) -> dict[UUID, PostView]:
        result = {}
        for post_id in post_ids:
            post = self.posts.get(post_id)
            if post is None or post.visibility != "visible":
                continue
            thread = post if post.parent_id is None else self.posts[post.parent_id]
            result[post_id] = PostView(
                post.id, thread.id, post.board_id, post.kind, thread.title or "", post.body
            )
        return result


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
