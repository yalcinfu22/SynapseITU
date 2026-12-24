"""Minimized Discovery search inputs (WBS-8.3, NFR-07).

These checks provide defense in depth. They do not replace consent,
approved provider configuration or trusted source-data adapters.
"""

import re
import unicodedata
from collections.abc import Sequence

from app.discovery.ports import OpportunityCandidate
from app.redaction import remove_contacts

MAX_TERMS = 50
MAX_TERM_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 1000
MAX_TITLE_LENGTH = 200
MAX_INSTITUTION_LENGTH = 200
MAX_RAW_TERM_LENGTH = 512
MAX_RAW_TITLE_LENGTH = 1024
MAX_RAW_INSTITUTION_LENGTH = 1024
MAX_RAW_DESCRIPTION_LENGTH = 8192

_URL = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://|www\.|mailto:)",
    re.IGNORECASE,
)

_ALLOWED_DOCUMENT_WHITESPACE = frozenset({"\n", "\r", "\t"})


class UnsafeSearchText(ValueError):
    """Search input cannot safely be prepared for matching."""


def _reject_control_characters(
    text: str,
    *,
    allow_document_whitespace: bool = False,
) -> None:
    """Reject hidden characters before whitespace normalization."""
    for character in text:
        if allow_document_whitespace and character in _ALLOWED_DOCUMENT_WHITESPACE:
            continue

        category = unicodedata.category(character)

        if category.startswith("C") or category in {
            "Zl",
            "Zp",
        }:
            raise UnsafeSearchText("Search text contains unsupported characters.")


def _reject_sensitive_text(text: str) -> None:
    """Detect supported contact formats and explicit URL patterns."""
    inspection_text = unicodedata.normalize(
        "NFKC",
        text,
    )

    if remove_contacts(inspection_text) != inspection_text:
        raise UnsafeSearchText("Search text contains potential contact information.")

    if _URL.search(inspection_text):
        raise UnsafeSearchText("Search text contains an unsupported URL.")


def _normalize_text(
    text: str,
    *,
    max_raw_length: int,
    allow_document_whitespace: bool = False,
) -> str:
    """Preserve meaningful text while normalizing whitespace."""
    if not isinstance(text, str):
        raise UnsafeSearchText("Search text must be a string.")

    if len(text) > max_raw_length:
        raise UnsafeSearchText("Search text exceeds the raw input limit.")

    _reject_control_characters(
        text,
        allow_document_whitespace=allow_document_whitespace,
    )

    normalized = unicodedata.normalize(
        "NFC",
        text,
    )

    normalized = " ".join(normalized.split())

    _reject_sensitive_text(normalized)

    return normalized


def prepare_terms(
    terms: Sequence[str],
) -> tuple[str, ...]:
    """Prepare bounded, deduplicated skills and interests.

    Reject the complete input when an unsafe term is found.
    Do not silently discard potentially sensitive student data.
    """
    if isinstance(terms, (str, bytes, bytearray)) or not isinstance(terms, Sequence):
        raise UnsafeSearchText("Search terms must be a sequence of strings.")

    if len(terms) > MAX_TERMS:
        raise UnsafeSearchText("Too many search terms.")

    normalized_terms: list[str] = []

    for term in terms:
        normalized = _normalize_text(term, max_raw_length=MAX_RAW_TERM_LENGTH)

        if not normalized:
            raise UnsafeSearchText("Search terms cannot be empty.")

        if len(normalized) > MAX_TERM_LENGTH:
            raise UnsafeSearchText("A search term exceeds the permitted length.")

        normalized_terms.append(normalized)

    # Detect contact information distributed across several terms.
    _reject_sensitive_text(" ".join(normalized_terms))

    unique_terms: list[str] = []
    seen: set[str] = set()

    for term in normalized_terms:
        key = term.casefold()

        if key not in seen:
            seen.add(key)
            unique_terms.append(term)

    return tuple(unique_terms)


def prepare_document(
    candidate: OpportunityCandidate,
) -> str:
    """Prepare minimized text from a visible opportunity.

    Only title, institution and a bounded description are included.
    Publication history and identifiers remain inside the application.
    """
    if not candidate.is_visible:
        raise UnsafeSearchText("Nonpublic opportunities cannot be prepared.")

    title = _normalize_text(
        candidate.title,
        max_raw_length=MAX_RAW_TITLE_LENGTH,
        allow_document_whitespace=True,
    )

    institution = _normalize_text(
        candidate.institution,
        max_raw_length=MAX_RAW_INSTITUTION_LENGTH,
        allow_document_whitespace=True,
    )

    description = _normalize_text(
        candidate.description,
        max_raw_length=MAX_RAW_DESCRIPTION_LENGTH,
        allow_document_whitespace=True,
    )

    if not title or not institution:
        raise UnsafeSearchText("Required opportunity information is missing.")

    if len(title) > MAX_TITLE_LENGTH:
        raise UnsafeSearchText("Opportunity title exceeds the permitted length.")

    if len(institution) > MAX_INSTITUTION_LENGTH:
        raise UnsafeSearchText("Institution name exceeds the permitted length.")

    # Check complete normalized values before truncating the description.
    # This also detects supported contact formats split across fields.
    _reject_sensitive_text(" ".join((title, institution, description)))

    fields = [
        title,
        institution,
    ]

    if description:
        fields.append(description[:MAX_DESCRIPTION_LENGTH].rstrip())

    return "\n".join(fields)
