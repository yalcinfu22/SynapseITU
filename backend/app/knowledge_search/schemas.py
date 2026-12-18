"""Response models of the knowledge search endpoint (the API contract)."""

from uuid import UUID

from pydantic import BaseModel

from app.knowledge_search.models import Mode, SearchResult, Snippet


class SnippetOut(BaseModel):
    post_id: UUID
    thread_id: UUID
    board_id: UUID
    kind: str
    thread_title: str
    excerpt: str
    link: str

    @classmethod
    def of(cls, s: Snippet) -> "SnippetOut":
        return cls(
            post_id=s.post_id,
            thread_id=s.thread_id,
            board_id=s.board_id,
            kind=s.kind,
            thread_title=s.thread_title,
            excerpt=s.excerpt,
            link=s.link,
        )


class SearchOut(BaseModel):
    items: list[SnippetOut]
    mode: Mode
    answer_found: bool

    @classmethod
    def of(cls, r: SearchResult) -> "SearchOut":
        return cls(
            items=[SnippetOut.of(s) for s in r.snippets],
            mode=r.mode,
            answer_found=r.answer_found,
        )
