"""The check of a Most Fitting reason (WBS-8.2): the code decides what a reason may name.

The model writes ``fit``, what of the CV summary fits, and ``gap``, what the opportunity asks
that the summary does not show. ``fit`` may name only entries of the catalogue that are in the
summary, and a number only when the summary has it. ``gap`` may name only entries of the
opportunity (its text and its required skills) that the summary does not have, and a number
only when the text of the opportunity has it. A ``fit`` that
fails is replaced by a sentence of the code; a ``gap`` that fails is left out. There is no new
call to the model.

This is a word check, not a proof. It knows only the entries of the catalogue and digits: a
statement with neither passes, and so does a wrong statement about a right entry.
"""

import re
from functools import cache

from app.catalogue import ENTRIES, KINDS, find
from app.eligibility.models import Opportunity
from app.text import fold

_WORD = re.compile(r"[0-9a-z+#]+")
_LIST_ITEM = re.compile(r'[^",:;|\[\]{}\n]+')
# Not "C" in "C++", "R" in "R&D" or "JS" in "Next.JS".
_SHORT = r"(?<![\w+#&.]){}(?![\w+#&])"
_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)?\b")  # a whole number, not the digits of "3D" or "o00"

# A Turkish ending on the last word of a spelling ("Python'daki", "veri bilimine"), and the
# last letter that changes before it ("robotik" -> "robotiğe").
_ENDING = 5
_SOFT = {"k": "g", "p": "b", "t": "d"}

SHARED = {"tr": "CV özetinizle ortak:", "en": "Shared with your CV summary:"}
NO_REASON = {
    "tr": "Bu sonuç için doğrulanmış bir gerekçe yok.",
    "en": "No verified reason for this result.",
}


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


@cache
def _spellings() -> list[tuple[tuple[str, ...], str]]:
    """Each spelling of each entry as words, the longest first. A spelling of one or two
    letters (C, R, Go, JS) is not used: it is a common word too, see ``_short_entries``."""
    found = {
        (words, term.name)
        for term in ENTRIES
        for spelling in (term.name, term.tr, *term.aliases)
        if len("".join(words := tuple(_words(spelling)))) > 2
    }
    return sorted(found, key=lambda s: (-len("".join(s[0])), -len(s[0]), s[1]))


def _ends(word: str, last: str) -> bool:
    """The word is the last word of a spelling, or it with a Turkish ending."""
    if word == last:
        return True
    stems = [last]
    if last[-1] in _SOFT:
        stems.append(last[:-1] + _SOFT[last[-1]])
    return any(word.startswith(stem) and len(word) - len(stem) <= _ENDING for stem in stems)


def named_entries(text: str) -> set[str]:
    """The English names of the entries that the text names. A longer spelling is found first,
    and its words are not used again ("SQLite" is not also "SQL")."""
    words = _words(text)
    used = [False] * len(words)
    names: set[str] = set()
    for spelling, name in _spellings():
        size = len(spelling)
        for start in range(len(words) - size + 1):
            end = start + size
            if any(used[start:end]):
                continue
            if words[start : end - 1] == list(spelling[:-1]) and _ends(
                words[end - 1], spelling[-1]
            ):
                names.add(name)
                used[start:end] = [True] * size
    return names


@cache
def _short_spellings() -> list[tuple[re.Pattern[str], str]]:
    return [
        (re.compile(_SHORT.format(re.escape(spelling))), term.name)
        for term in ENTRIES
        for spelling in dict.fromkeys((term.name, term.tr, *term.aliases))
        if len(spelling) <= 2
    ]


def _short_entries(text: str) -> set[str]:
    """The entries with a spelling of one or two letters that the text has as a word, in the
    exact case ("Go", not "go"). "Go" at the start of a sentence counts too: when in doubt,
    the code writes the reason."""
    return {name for pattern, name in _short_spellings() if pattern.search(text)}


@cache
def _turkish_names() -> dict[str, str]:
    return {term.name: term.tr for term in ENTRIES}


def _display(name: str, language: str) -> str:
    """The name of an entry in the language of the run: the Turkish name for "tr"."""
    return _turkish_names()[name] if language == "tr" else name


def required_entries(opportunity: Opportunity) -> set[str]:
    """The English names of the entries that the opportunity requires, must-have or not."""
    skills = (r.threshold.get("skill") for r in opportunity.requirements if r.rule_type == "skill")
    entries = (find("skill", skill) for skill in skills if isinstance(skill, str))
    return {entry.name for entry in entries if entry is not None}


def _listed_entries(summary: str) -> set[str]:
    """The entries that are a whole item of a list of the summary, also "C", "R" and "Go"."""
    entries = (find(kind, item) for item in _LIST_ITEM.findall(summary) for kind in KINDS)
    return {entry.name for entry in entries if entry is not None}


def _all_names(text: str) -> set[str]:
    return named_entries(text) | _short_entries(text)


def _numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(text))


def checked_reason(
    fit: str,
    gap: str,
    summary: str,
    opportunity: str,
    language: str,
    required: set[str] | frozenset[str] = frozenset(),
) -> tuple[str, bool]:
    """The reason for the page, and whether ``fit`` was replaced. ``required`` has the names of
    ``required_entries``: the prompt does not show the requirements, but the page does."""
    have = named_entries(summary) | _listed_entries(summary)
    offered = named_entries(opportunity) | required
    if not (_all_names(fit) <= have and _numbers(fit) <= _numbers(summary)):
        shared = sorted((_display(name, language) for name in have & offered), key=str.casefold)
        text = f"{SHARED[language]} {', '.join(shared)}." if shared else NO_REASON[language]
        return text, True
    fit, gap = fit.strip(), gap.strip()
    asked = (offered | _short_entries(opportunity)) - have
    if gap and _all_names(gap) <= asked and _numbers(gap) <= _numbers(opportunity):
        return f"{fit} {gap}", False
    return fit, False
