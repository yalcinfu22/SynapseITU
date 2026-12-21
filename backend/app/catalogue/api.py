"""The catalogue for the pages: the entries that fit a typed text, and the two names of each.

``GET /catalogue/terms?kind=skill&q=reac`` is for the picker of a skill or an interest.
With no ``q`` the route gives all entries of the kind, so a page can show a stored English name
in the language of the user. The list is data of the application, not of a user: there is no
database read.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

from app.auth.current_user import CurrentUser, get_current_user
from app.catalogue.lookup import Kind, entries, search
from app.errors import error_responses

router = APIRouter(prefix="/catalogue", tags=["catalogue"])


class TermOut(BaseModel):
    name: str  # English; the text to store
    tr: str  # Turkish; the same text where the word is the same
    matched: str | None = None  # the spelling that fits the typed text, when it is not the name


class TermsOut(BaseModel):
    items: list[TermOut]


@router.get("/terms", response_model=TermsOut, responses=error_responses(401, 403, 422))
async def terms(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    response: Response,
    kind: Kind,
    q: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> TermsOut:
    """The entries of one kind: the best ``limit`` for the text ``q``, or all with no ``q``."""
    response.headers["Cache-Control"] = "private, max-age=3600"
    if q is None:
        return TermsOut(items=[TermOut(name=t.name, tr=t.tr) for t in entries(kind)])
    return TermsOut(
        items=[
            TermOut(name=term.name, tr=term.tr, matched=matched)
            for term, matched in search(kind, q, limit)
        ]
    )
