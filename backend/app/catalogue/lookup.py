"""Find a catalogue entry by one of its spellings.

An entry has an English name, a Turkish name and other spellings of the same thing
(``app.catalogue.terms``). The English name is the identity of the entry: it is the text that
the application stores. A spelling is found by its key, so "Node.js", "NodeJS" and "node js" are
one spelling, and "makine ogrenmesi" finds "Machine learning".
"""

import unicodedata
from dataclasses import dataclass
from typing import Literal

from app.catalogue.terms import TERMS
from app.text import fold

Kind = Literal["skill", "interest"]
KINDS: tuple[Kind, ...] = ("skill", "interest")

# Left out of a key: "React.js" and "ReactJS", "scikit-learn" and "scikit learn", "CI/CD" and "CI CD".
# "+" and "#" stay, so "C", "C++" and "C#" are three keys.
_SEPARATORS = str.maketrans("", "", " .-_/")


@dataclass(frozen=True)
class Term:
    name: str  # English; stored and compared
    tr: str  # Turkish; the same text where the word is the same
    aliases: tuple[str, ...]
    kinds: frozenset[str]

    @property
    def spellings(self) -> tuple[str, ...]:
        return (self.name, self.tr, *self.aliases)


def key(text: str) -> str:
    """The key of a spelling: the normal form of the search (``app.text.fold``: no case, no
    Turkish letters, no accents) after NFKC, with no separators."""
    return fold(unicodedata.normalize("NFKC", text)).translate(_SEPARATORS)


def _build() -> tuple[tuple[Term, ...], dict[str, dict[str, Term]]]:
    entries = []
    index: dict[str, dict[str, Term]] = {kind: {} for kind in KINDS}
    for name, tr, aliases, kind in TERMS:
        kinds = frozenset(KINDS) if kind == "both" else frozenset({kind})
        term = Term(name, tr, tuple(aliases), kinds)
        entries.append(term)
        for spelling in term.spellings:
            spelling_key = key(spelling)
            if not spelling_key:
                raise ValueError(f"catalogue: '{spelling}' of '{name}' has an empty key")
            for one in kinds:
                other = index[one].setdefault(spelling_key, term)
                if other is not term:
                    # Two entries of one kind with one key would make a lookup a guess.
                    raise ValueError(
                        f"catalogue: '{spelling}' of '{name}' has the key of '{other.name}'"
                    )
    return tuple(entries), index


ENTRIES, _INDEX = _build()


def find(kind: Kind, text: str) -> Term | None:
    """The entry of this kind that has this spelling, or None. Never a part of a longer text."""
    return _INDEX[kind].get(key(text))
