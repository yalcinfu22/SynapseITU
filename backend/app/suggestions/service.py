"""Suggestions while a user types a skill, an interest or a field of study.

A suggestion is a term the platform already knows: an entry of the catalogue
(``app.catalogue``, skills and interests) or a term that published opportunities and the
imported university programs use. The user can still enter a term that is not suggested.
Student profiles are never a source: they are private (NFR-06).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from app.catalogue import ENTRIES, key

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
        wanted = key(query)
        if not wanted:
            return []
        candidates: list[tuple[Suggestion, tuple[str, ...]]] = []
        if kind != "field_of_study":
            for entry in ENTRIES:
                if kind in entry.kinds:
                    label = entry.tr if language == "tr" else entry.name
                    candidates.append((Suggestion(entry.name, label), entry.spellings))
        if self.repository is not None:
            for term in await self.repository.terms(kind):
                text = " ".join(term.split())
                if text:
                    candidates.append((Suggestion(text, text), (text,)))

        ranked: list[tuple[int, str, Suggestion]] = []
        seen: set[str] = set()
        for suggestion, spellings in candidates:
            identity = key(suggestion.value)
            if identity in seen:
                continue  # the catalogue comes first, so its name wins
            keys = [key(spelling) for spelling in spellings]
            if any(k.startswith(wanted) for k in keys):
                rank = 0
            elif any(wanted in k for k in keys):
                rank = 1
            else:
                continue
            seen.add(identity)
            ranked.append((rank, suggestion.label.casefold(), suggestion))
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [suggestion for _, _, suggestion in ranked[: max(1, min(limit, MAX_LIMIT))]]
