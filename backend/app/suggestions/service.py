"""Suggestions while a user types a skill, an interest or a field of study.

A suggestion is a term the platform already knows: an entry of the catalogue
(``app.catalogue``, skills and interests) or a term that published opportunities and the
imported university programs use. The user can still enter a term that is not suggested.
Student profiles are never a source: they are private (NFR-06).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from app.catalogue import key
from app.catalogue.lookup import search

Kind = Literal["skill", "interest", "field_of_study"]
KINDS: tuple[Kind, ...] = ("skill", "interest", "field_of_study")
MAX_LIMIT = 20


@dataclass(frozen=True)
class Suggestion:
    value: str  # what the form stores
    label: str  # what the user reads, in the page language


class SuggestionRepository(Protocol):
    async def terms(self, kind: Kind) -> Sequence[str]:
        """The terms of this kind in public data, distinct."""
        ...


class SuggestionService:
    """``repository`` is None without a database: the catalogue still answers."""

    def __init__(self, repository: SuggestionRepository | None = None) -> None:
        self.repository = repository

    async def suggest(
        self, kind: Kind, query: str, *, language: str = "en", limit: int = 10
    ) -> list[Suggestion]:
        """Matches at the start of a term before matches inside one; inside each group the
        catalogue entries come first, in the order of its picker (``app.catalogue.lookup.
        search``, as ``GET /catalogue/terms``), then the published terms by name."""
        wanted = key(query)
        if not wanted:
            return []
        limit = max(1, min(limit, MAX_LIMIT))
        groups: dict[tuple[int, int], list[Suggestion]] = {
            (rank, source): [] for rank in (0, 1) for source in (0, 1)
        }
        seen: set[str] = set()
        if kind != "field_of_study":
            for term, _ in search(kind, query, MAX_LIMIT):
                starts = any(key(spelling).startswith(wanted) for spelling in term.spellings)
                label = term.tr if language == "tr" else term.name
                groups[(0 if starts else 1, 0)].append(Suggestion(term.name, label))
                seen.add(key(term.name))
        if self.repository is not None:
            published: list[tuple[int, str, str]] = []
            for term in await self.repository.terms(kind):
                text = " ".join(term.split())
                identity = key(text)
                if not identity or identity in seen:
                    continue  # a catalogue entry keeps its own name
                if identity.startswith(wanted):
                    rank = 0
                elif wanted in identity:
                    rank = 1
                else:
                    continue
                seen.add(identity)
                published.append((rank, text.casefold(), text))
            for rank, _, text in sorted(published):
                groups[(rank, 1)].append(Suggestion(text, text))
        ordered = [item for group in sorted(groups) for item in groups[group]]
        return ordered[:limit]
