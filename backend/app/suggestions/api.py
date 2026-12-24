"""HTTP route of the suggestions (FR-17, FR-25; ADR-0004).

Anyone can read them: they come from the catalogue and from public data only.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from app.errors import error_responses
from app.suggestions.service import MAX_LIMIT, Kind, SuggestionService

router = APIRouter(tags=["suggestions"])


class SuggestionOut(BaseModel):
    value: str
    label: str


class SuggestionsOut(BaseModel):
    items: list[SuggestionOut]


@router.get("/suggestions", responses=error_responses(422))
async def suggestions(
    request: Request,
    kind: Kind,
    q: Annotated[str, Query(max_length=100, description="What the user has typed")],
    lang: Literal["tr", "en"] = "en",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 10,
) -> SuggestionsOut:
    """Known terms that match what the user typed: ``value`` is stored, ``label`` shown. An
    empty list means no known term matches; the user can still enter their own."""
    service: SuggestionService = request.app.state.suggestion_service
    found = await service.suggest(kind, q, language=lang, limit=limit)
    return SuggestionsOut(items=[SuggestionOut(value=s.value, label=s.label) for s in found])
