"""Best-effort contact filtering, not a complete PII anonymizer (NFR-07)."""

import re

REDACTED = "[REDACTED]"
_CONTACT_LINE = re.compile(
    r"^\s*(?:full name|name|ad soyad|ad[ıi] soyad[ıi]|e-?mail|e-posta|"
    r"phone|telephone|tel|telefon|mobile|address|adres|date of birth|"
    r"doğum tarihi|student id|öğrenci numarası|linkedin|website)\s*:\s*.*$",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_URL = re.compile(r"(?:https?://|www\.)[^\s,;]+", re.IGNORECASE)
_INTERNATIONAL_PHONE = re.compile(r"(?<!\w)\+\d(?:[ .()-]*\d){7,14}(?!\w)")


def minimize_cv_text(cv_text: str) -> str:
    """Remove common contact fields from text already selected by the caller.

    The upload adapter must supply only necessary, consented CV text. Names,
    IDs, addresses and arbitrary personal data cannot all be recognized by regex.
    """
    text = "\n".join(
        REDACTED if _CONTACT_LINE.fullmatch(line) else line for line in cv_text.splitlines()
    )
    for pattern in (_EMAIL, _URL, _INTERNATIONAL_PHONE):
        text = pattern.sub(REDACTED, text)
    return text.strip()
