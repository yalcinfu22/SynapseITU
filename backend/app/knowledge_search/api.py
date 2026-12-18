"""HTTP route of the knowledge search (WBS-10.1, FR-52, US-44). Conventions: ADR-0004.

Anyone can search, without an account: the boards are public (FR-46). The route answers
503 ``not_configured`` while no storage is configured (Design Spec, Section 2, R3).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.errors import ApiError, error_responses
from app.knowledge_search.schemas import SearchOut
from app.knowledge_search.service import KnowledgeSearchService

router = APIRouter(tags=["knowledge-search"])


def get_knowledge_search_service(request: Request) -> KnowledgeSearchService:
    service = request.app.state.knowledge_search_service
    if service is None:
        raise ApiError(503, "not_configured", "The knowledge search is not available yet.")
    return service


@router.get("/knowledge-search", responses=error_responses(422, 503))
async def search_knowledge(
    service: Annotated[KnowledgeSearchService, Depends(get_knowledge_search_service)],
    q: Annotated[str, Query(min_length=1, max_length=500, description="The question")],
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> SearchOut:
    """Snippets of board posts that answer the question, each linking to its post.

    ``mode`` is ``full_text`` when the AI part did not answer in time (FR-52, NFR-17);
    ``answer_found`` is false when nothing matched, so the client can offer to ask on a board.
    """
    if not q.strip():
        raise ApiError(422, "validation_failed", "Write a question to search for.")
    return SearchOut.of(await service.search(q.strip(), limit))
