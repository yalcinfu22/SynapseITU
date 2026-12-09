"""What the knowledge search reads and returns (WBS-10.1, FR-52)."""

import hashlib
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

Mode = Literal["hybrid", "full_text"]


def indexed_text(title: str | None, body: str) -> str:
    """The text of a post that is embedded: its thread's title (a reply gets the title of its
    question or discussion, for context) and its body. PostgreSQL builds the same text."""
    return f"{title}\n\n{body}" if title else body


def content_hash(text: str) -> str:
    """SHA-256 of the indexed text, as hex; the same as PostgreSQL's sha256() in
    db_repository.py. An unchanged post keeps its hash and is not embedded again."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PostText:
    """A visible post whose embedding is missing or out of date."""

    post_id: UUID
    text: str
    content_hash: str


@dataclass(frozen=True)
class Hit:
    """One post found by one of the two searches; lower ``distance`` or higher ``rank`` is
    closer."""

    post_id: UUID
    distance: float | None = None  # cosine distance, vector search
    rank: float | None = None  # ts_rank, full-text search


@dataclass(frozen=True)
class PostView:
    """What a snippet needs about a post."""

    post_id: UUID
    thread_id: UUID  # the post itself for a question or discussion, its parent for a reply
    board_id: UUID
    kind: str
    thread_title: str
    body: str


@dataclass(frozen=True)
class Snippet:
    """A short excerpt of a post with the link that opens the post inside its thread."""

    post_id: UUID
    thread_id: UUID
    board_id: UUID
    kind: str
    thread_title: str
    excerpt: str
    link: str  # /posts/{thread_id}#post-{post_id}: GET /posts/{id} opens the thread


@dataclass(frozen=True)
class SearchResult:
    snippets: list[Snippet]
    mode: Mode  # "full_text" when the embedding call failed or timed out (FR-52, MC-12)

    @property
    def answer_found(self) -> bool:
        return bool(self.snippets)
