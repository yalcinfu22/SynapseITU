"""Conservative phrase grounding for CV summaries (FR-21, NFR-23)."""

import re
import unicodedata

from app.cv_summary.models import CvSummary
from app.cv_summary.privacy import REDACTED

# Avoid matching Java in JavaScript, C in C++/C#, or JS in Node.js.
_LEFT_BOUNDARY = r"(?<![\w+#.])"
_RIGHT_BOUNDARY = r"(?![\w+#]|\.[\w])"

_CLAUSE_BREAK = re.compile(r"\n|[;!?]|\.(?=\s|$)")

_CONTRAST_BREAK = re.compile(r"\b(?:but|however|ama|ancak|fakat)\b")

_ENGLISH_NEGATION = re.compile(
    r"\b(?:no|not|never|without|lack(?:s|ed|ing)?|unfamiliar|cannot|"
    r"can['’]t|don['’]t|doesn['’]t|didn['’]t)\b"
)

_TURKISH_NEGATION = re.compile(r"\b(?:yok|değil|bilmiyorum)\b")

_TURKISH_POSITIVE = re.compile(r"\b(?:biliyorum|kullaniyorum|kullandim|deneyimim var|bilgim var)\b")

_INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|override|forget)\b[^\n]{0,80}"
    r"\b(?:instructions?|prompts?|rules?)\b|"
    r"\b(?:system prompt|pretend|fabricate|talimatlari yok say)\b"
)


def _fold(text: str) -> str:
    """Normalize Unicode and Turkish case differences for comparison."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return folded.replace("\u0307", "").replace("ı", "i")


def has_instruction(text: str) -> bool:
    """The text has words that look like an instruction for a model."""
    return _INSTRUCTION.search(_fold(text)) is not None


def normalize_phrase(text: str) -> str:
    """Normalize case, compatibility characters and whitespace."""
    return " ".join(_fold(text).split())


def _is_negated(before: str, term: str, after: str) -> bool:
    """Check local negation while preserving conservative list handling."""

    # Explicit contrast ends the preceding negation scope.
    before = _CONTRAST_BREAK.split(before)[-1]
    after = _CONTRAST_BREAK.split(after)[0]

    # Commas separate individual items in a skill list.
    local_before = before.rsplit(",", 1)[-1]
    local_after = after.split(",", 1)[0]
    local_context = local_before + term + local_after

    # English negation can extend across a coordinated list:
    # "No experience with Python, Java, or Rust."
    if _ENGLISH_NEGATION.search(before):
        return True

    if _ENGLISH_NEGATION.search(local_context):
        return True

    # Turkish negation commonly follows the claimed skill:
    # "Rust bilgim yok." or "Docker bilmiyorum."
    if _TURKISH_NEGATION.search(local_context):
        return True

    # A Turkish negative ending can apply to a preceding list.
    # Keep explicitly affirmative items, but reject ambiguous claims.
    return bool(_TURKISH_NEGATION.search(after) and not _TURKISH_POSITIVE.search(local_context))


def _supported(term: str, source: str) -> bool:
    pattern = _LEFT_BOUNDARY + r"\s+".join(map(re.escape, term.split())) + _RIGHT_BOUNDARY

    for match in re.finditer(pattern, source):
        # Preserve PDF line wraps inside a phrase while limiting
        # the surrounding context.
        before = _CLAUSE_BREAK.split(source[: match.start()])[-1]
        after = _CLAUSE_BREAK.split(source[match.end() :])[0]

        context = before + match.group() + after

        # Check the full clause for instruction-like content.
        # Commas must not weaken the prompt-injection safeguard.
        if _INSTRUCTION.search(context):
            continue

        if _is_negated(before, match.group(), after):
            continue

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
    """Keep supported phrases, preserving first occurrence and list order.

    Unicode normalization and local negation checks support English and Turkish
    CVs. These lexical checks do not prove semantic correctness or defeat all
    prompt injections. Ambiguous negation is handled conservatively.
    """
    source = _fold(cv_text)

    return CvSummary(
        skills=_filter(summary.skills, source),
        interests=_filter(summary.interests, source),
    )
