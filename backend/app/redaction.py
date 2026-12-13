"""Remove contact data from a free text before it goes to an AI provider (NFR-07).

Best effort: the function knows e-mail addresses and phone numbers. It does not know names
or addresses, so it does not replace the allow-list of fields.
"""

import re

REMOVED = "[removed]"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# With a country code: "+" and 8 to 15 digits (E.164), with spaces, dots, hyphens or brackets.
_INTERNATIONAL = re.compile(r"(?<![\w+])\+\d[\d ().-]{6,18}\d(?!\w)")
# The national form of Turkey: 0, area or operator code, and 7 digits.
_NATIONAL = re.compile(r"(?<![\w+.-])\(?0\d{3}\)?[ .-]?\d{3}[ .-]?\d{2}[ .-]?\d{2}(?![\w-])")


def _international(match: re.Match[str]) -> str:
    digits = sum(c.isdigit() for c in match.group())
    return REMOVED if 8 <= digits <= 15 else match.group()


def remove_contacts(text: str) -> str:
    text = _EMAIL.sub(REMOVED, text)
    text = _INTERNATIONAL.sub(_international, text)
    return _NATIONAL.sub(REMOVED, text)
