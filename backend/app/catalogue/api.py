"""The catalogue for the pages: the entries that fit a typed text, and the two names of each.

``GET /catalogue/terms?kind=skill&q=reac`` is for the picker of a skill or an interest.
With no ``q`` the route gives all entries of the kind with their other spellings, so a page can
show a stored English name in the language of the user. ``POST /catalogue/terms/match`` gives
the entry of each of up to 50 texts, for texts that a page has already. The list is data of the
application, not of a user: there is no database read.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from app.auth.current_user import CurrentUser, get_current_user
from app.catalogue.lookup import Kind, entries, find, search
from app.errors import error_responses

router = APIRouter(prefix="/catalogue", tags=["catalogue"])


class TermOut(BaseModel):
    name: str  # English; the text to store
    tr: str  # Turkish; the same text where the word is the same
    matched: str | None = None  # the spelling that fits the typed text, when it is not the name


class EntryOut(BaseModel):
    """A row of the list with no ``q``: all spellings of the entry and its kind."""

    name: str
    tr: str
    aliases: list[str]
    kind: Kind


class TermsOut(BaseModel):
    items: list[TermOut] | list[EntryOut]


MAX_TEXT = 50  # the longest text that is looked up, as for ``q``


class MatchIn(BaseModel):
    kind: Kind
    texts: list[str] = Field(max_length=50)


class MatchOut(BaseModel):
    text: str
    name: str | None  # the English name of the entry; None when the text is no spelling


class MatchesOut(BaseModel):
    items: list[MatchOut]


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
        return TermsOut(
            items=[
                EntryOut(name=t.name, tr=t.tr, aliases=list(t.aliases), kind=kind)
                for t in entries(kind)
            ]
        )
    return TermsOut(
        items=[
            TermOut(name=term.name, tr=term.tr, matched=matched)
            for term, matched in search(kind, q, limit)
        ]
    )


@router.post("/terms/match", response_model=MatchesOut, responses=error_responses(401, 403, 422))
async def match(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    response: Response,
    body: MatchIn,
) -> MatchesOut:
    """The entry of each text: its English name, or None. A text longer than 50 characters is
    not looked up."""
    response.headers["Cache-Control"] = "private"
    return MatchesOut(
        items=[
            MatchOut(
                text=text,
                name=(
                    term.name if len(text) <= MAX_TEXT and (term := find(body.kind, text)) else None
                ),
            )
            for text in body.texts
        ]
    )
