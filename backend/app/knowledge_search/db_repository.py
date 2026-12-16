"""PostgreSQL storage of the knowledge search (ADR-0003; tables of migrations 003 and 010).

The queries are written in SQL: they use pgvector's cosine distance (``<=>``) and PostgreSQL
full-text search, which read most clearly as SQL. Vectors are passed as text and cast to
``vector``, so no extra driver package is needed.
"""

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from uuid import UUID

from sqlalchemy import bindparam, text

from app.db import Database
from app.knowledge_search.models import Hit, PostText, PostView

# The indexed text and its hash, built as models.indexed_text() and models.content_hash() do:
# the thread's title (for a reply, its parent's), a blank line, then the body.
_TEXT = """CASE WHEN coalesce(p.title, t.title) IS NULL THEN p.body
            ELSE coalesce(p.title, t.title) || E'\\n\\n' || p.body END"""
_HASH = f"encode(sha256(convert_to({_TEXT}, 'UTF8')), 'hex')"
# Searchable: the post is visible and so is its thread (a reply under a hidden question is not
# shown on the board either). ``t`` is the parent, joined with LEFT JOIN posts t.
_SEARCHABLE = "p.visibility = 'visible' AND coalesce(t.visibility, 'visible') = 'visible'"

_PENDING = text(f"""
    SELECT p.id AS post_id, {_TEXT} AS text, {_HASH} AS content_hash
    FROM posts p
    LEFT JOIN posts t ON t.id = p.parent_id
    LEFT JOIN post_embeddings e ON e.post_id = p.id AND e.embedding_model = :model
    WHERE {_SEARCHABLE} AND (e.post_id IS NULL OR e.content_hash <> {_HASH})
    ORDER BY p.created_at, p.id
    LIMIT :limit
""")

_SAVE = text(f"""
    INSERT INTO post_embeddings (post_id, embedding_model, content_hash, embedding, embedded_at)
    SELECT p.id, :model, :content_hash, CAST(:vector AS vector), :at
    FROM posts p
    LEFT JOIN posts t ON t.id = p.parent_id
    -- Nothing if the post was deleted, hidden or edited since it was read for embedding: the
    -- vector would describe text the post no longer has (review of #111).
    WHERE p.id = :post_id AND {_SEARCHABLE} AND {_HASH} = :content_hash
    ON CONFLICT (post_id, embedding_model) DO UPDATE
    SET content_hash = EXCLUDED.content_hash,
        embedding = EXCLUDED.embedding,
        embedded_at = EXCLUDED.embedded_at
""")

_NEAREST = text(f"""
    SELECT e.post_id, e.embedding <=> CAST(:vector AS vector) AS distance
    FROM post_embeddings e
    JOIN posts p ON p.id = e.post_id
    LEFT JOIN posts t ON t.id = p.parent_id
    -- Only a vector of the post's current text: after an edit, the old vector is not used
    -- until the indexer embeds the new text (review of #111).
    WHERE e.embedding_model = :model AND {_SEARCHABLE} AND e.content_hash = {_HASH}
    ORDER BY distance, e.post_id
    LIMIT :limit
""")

_FULL_TEXT = text(f"""
    SELECT p.id AS post_id, ts_rank(p.search_document, q) AS rank
    FROM to_tsquery('simple', :query) q, posts p
    LEFT JOIN posts t ON t.id = p.parent_id
    WHERE {_SEARCHABLE} AND p.search_document @@ q
    ORDER BY rank DESC, p.created_at DESC, p.id
    LIMIT :limit
""")

_VIEWS = text(f"""
    SELECT p.id AS post_id, coalesce(p.parent_id, p.id) AS thread_id, p.board_id, p.kind,
           coalesce(t.title, p.title) AS thread_title, p.body
    FROM posts p
    LEFT JOIN posts t ON t.id = p.parent_id
    WHERE p.id IN :ids AND {_SEARCHABLE}
""").bindparams(bindparam("ids", expanding=True))


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


class SqlKnowledgeSearchRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def transaction(self) -> AbstractAsyncContextManager[None]:
        return self._database.transaction()

    async def pending_posts(self, model: str, limit: int) -> list[PostText]:
        rows = await self._database.session().execute(_PENDING, {"model": model, "limit": limit})
        return [PostText(r.post_id, r.text, r.content_hash) for r in rows]

    async def save_embedding(
        self, post: PostText, model: str, vector: Sequence[float], at: datetime
    ) -> bool:
        result = await self._database.session().execute(
            _SAVE,
            {
                "post_id": post.post_id,
                "model": model,
                "content_hash": post.content_hash,
                "vector": _vector_literal(vector),
                "at": at,
            },
        )
        return result.rowcount == 1

    async def nearest(self, vector: Sequence[float], model: str, limit: int) -> list[Hit]:
        rows = await self._database.session().execute(
            _NEAREST, {"vector": _vector_literal(vector), "model": model, "limit": limit}
        )
        return [Hit(r.post_id, distance=float(r.distance)) for r in rows]

    async def full_text(self, terms: Sequence[str], limit: int) -> list[Hit]:
        if not terms:
            return []
        # The terms are words (\w+, service.py): to_tsquery gets no operators but our "|".
        rows = await self._database.session().execute(
            _FULL_TEXT, {"query": " | ".join(terms), "limit": limit}
        )
        return [Hit(r.post_id, rank=float(r.rank)) for r in rows]

    async def views(self, post_ids: Sequence[UUID]) -> dict[UUID, PostView]:
        if not post_ids:
            return {}
        rows = await self._database.session().execute(_VIEWS, {"ids": list(post_ids)})
        return {
            r.post_id: PostView(r.post_id, r.thread_id, r.board_id, r.kind, r.thread_title, r.body)
            for r in rows
        }
