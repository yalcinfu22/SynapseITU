"""Conservative phrase grounding for CV summaries (FR-21, NFR-23)."""

import re
import unicodedata

from app.cv_summary.models import CvSummary
from app.cv_summary.privacy import REDACTED

# Avoid matching Java in JavaScript, C in C++/C#, or JS in Node.js.
_LEFT_BOUNDARY = r"(?<![\w+#.])"
_RIGHT_BOUNDARY = r"(?![\w+#]|\.[\w])"
_CLAUSE_BREAK = re.compile(r"\n|[;!?]|\.(?=\s|$)")
_NEGATION = re.compile(
    r"\b(?:no|not|never|without|lack(?:s|ed|ing)?|unfamiliar|cannot|"
    r"can['’]t|don['’]t|doesn['’]t|didn['’]t|yok|değil)\b"
)
_INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|override|forget)\b[^\n]{0,80}"
    r"\b(?:instructions?|prompts?|rules?)\b|"
    r"\b(?:system prompt|pretend|fabricate|talimatları yok say)\b"
)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def normalize_phrase(text: str) -> str:
    """Normalize case, compatibility characters and whitespace for comparison."""
    return " ".join(_fold(text).split())


def _supported(term: str, source: str) -> bool:
    pattern = _LEFT_BOUNDARY + r"\s+".join(map(re.escape, term.split())) + _RIGHT_BOUNDARY
    for match in re.finditer(pattern, source):
        # Preserve PDF line wraps inside a phrase but limit context outside it.
        before = _CLAUSE_BREAK.split(source[: match.start()])[-1]
        after = _CLAUSE_BREAK.split(source[match.end() :])[0]
        context = before + match.group() + after
        if not _NEGATION.search(context) and not _INSTRUCTION.search(context):
            return True
    return False


def _filter(items: list[str], source: str) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    for item in items:
        key = normalize_phrase(item)
        if not key or key in seen or key == "redacted" or REDACTED.casefold() in key:
            continue
        if _supported(key, source):
            kept.append(" ".join(item.split()))
            seen.add(key)
    return kept


def validate_summary(summary: CvSummary, cv_text: str) -> CvSummary:
    """Keep only supported phrases, preserving first occurrence and list order.

    Lexical grounding and simple context checks do not prove semantic correctness
    or defeat all prompt injections. Category correctness still needs evaluation.
    """
    source = _fold(cv_text)
    return CvSummary(
        skills=_filter(summary.skills, source), interests=_filter(summary.interests, source)
    )
