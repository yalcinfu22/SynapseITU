"""Home addresses in the text of a CV (NFR-07).

Best effort, in Turkish and English: a line with an address label, a street word with a
number, a door or flat number, and a postcode with a place. A place name alone ("Leeds"), or
a street with no number and no label, is not found.
"""

import re

_CAP = r"[A-ZÇĞİÖŞÜ]"
_NAME = rf"{_CAP}[\w.'’-]*"
_LABEL = (
    r"(?:(?:home|residential|residence|postal|mailing|street|current|permanent|contact)\s+)?"
    r"address"
    r"|(?:(?:ev|açık|posta|iletişim|yazışma|ikamet(?:g[aâ]h)?)\s+)?adres(?:i|im)?"
    r"|ikamet(?:g[aâ]h(?:ı|i|ım|im)?)?"
)
_LABEL_LINE = re.compile(rf"^\W*(?:{_LABEL})\s*(?:[:\-–—]\s*(.*))?$")
# In a line with other text. "IP address:" and "MAC address:" are not a home.
_INLINE_LABEL = re.compile(rf"(?<!\bip )(?<!\bmac )\b(?:{_LABEL})\s*:")

_STREET = (
    r"(?:Street|STREET|St|ST|Avenue|AVENUE|Ave|AVE|Road|ROAD|Rd|RD|Boulevard|BOULEVARD|"
    r"Blvd|BLVD|Lane|LANE|Terrace|TERRACE)\b"
)
_CADDE = r"(?:Cadde(?:si)?|CADDE(?:S[İI])?|Soka(?:k|ğı)|SOKA(?:K|ĞI)|Bulvar(?:ı)?|BULVAR(?:I)?)\b"
_ADDRESS = re.compile(
    "|".join(
        (
            # 123 Example Street; 7 oak street, ...
            rf"\b\d+[A-Za-z]?,?\s+(?:{_NAME}\s+){{1,3}}{_STREET}",
            r"\b\d+[a-z]?\s+(?:(?!(?:of|a|an|the|per|in|on|from|for|and|to|at|different)\b)"
            r"[a-z]+\s+){1,2}(?:street|avenue|road|boulevard)(?=\s*(?:[,.;]|$))",
            r"\b\d+(?:st|nd|rd|th)\s+(?:Street|Avenue|Ave|Road)\b",
            # Oak Street No. 5; Oak Road 12
            rf"\b{_NAME}\s+{_STREET}\.?,?\s*(?:[Nn][Oo]\b\.?\s*:?\s*|#\s*)?\d",
            r"\b(?:Apt|APT|Apartment|APARTMENT|Flat|FLAT|Suite|SUITE)\b\.?\s*"
            r"(?:[Nn]o\.?\s*:?\s*|#\s*)?\d",
            r"\bP\.?\s?O\.?\s+[Bb][Oo][Xx]\s+\d",
            # Ornek Mah.; Deneme Sok.; Örnek Mahallesi
            rf"\b(?:{_NAME}|\d+\.?)\s+(?:Mah|Mh|Cad|Cd|Sok|Sk|Blv|Bulv)\.",
            rf"\b(?:{_NAME}|\d+\.?)\s+(?:MAH|MH|SOK|SK|BLV|BULV)\.",
            r"\b[^\W\d_]+\s+(?:mah|sok|cad)\.[^\n]{0,40}?\d",
            r"\b(?:Mah|Sok|Sk|Cad|Cd)\s+(?:[Nn][Oo]\b\.?\s*:?\s*)?\d",
            rf"\b{_NAME}\s+(?:CAD|CD)\.?\s*(?:NO\b|{_NAME}\s+SOK)",
            rf"\b{_NAME}\s+(?:Mahallesi|MAHALLES[İI])\b",
            # Deneme Caddesi 14; Deneme Sokak, No 3; 1234. Sokak
            rf"\b{_NAME}\s+{_CADDE}[^\n]{{0,30}}?\d",
            rf"\b\d+\.?\s+{_CADDE}",
            rf"\b{_NAME}\s+(?:Sitesi|Apartmanı|SİTESİ|APARTMANI)\b[^\n]{{0,20}}?"
            r"(?:\b[Bb][Ll][Oo][Kk]\b|\b[DN][Oo]?\s*[:.]\s*\d)",
            # No: 12 (at the start or after punctuation: "Certificate No: 3" stays); Kat 3
            r"(?:^|[,;/|(\-–])\s*[Nn][Oo]\s*:\s*\d",
            r"\b(?:Daire|DA[İI]RE|Kat|KAT)\s*[:.]?\s*\d",
            # 34467 Sarıyer/İstanbul; Sarıyer, İstanbul 34467; LS1 4AB; Springfield, IL 62704
            rf"\b(?!\d\d000)\d{{5}}\s+{_NAME}\s*[/,]\s*{_CAP}",
            rf"\b\d{{5}}\s+{_NAME}\s*/\s*{_CAP}",
            rf"^\W*\d{{5}}\s+{_NAME}\W*$",
            rf"\b{_NAME}\s*[/,]\s*{_NAME},?\s+(?!\d\d000)\d{{5}}\b",
            r"\b[A-Z]{1,2}\d[A-Z\d]?\s+\d[A-Z]{2}\b",
            r",\s*[A-Z]{2}\s+\d{5}\b",
        )
    ),
    re.MULTILINE,
)
_MAX_NEXT_LINES = 3
_MAX_NEXT_WORDS = 6


def _lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "i").lower().replace("ikametgahi", "ikametgahı")


def has_address(text: str) -> bool:
    return (
        _ADDRESS.search(text) is not None
        or _INLINE_LABEL.search(_lower(text)) is not None
        or any(_LABEL_LINE.match(_lower(line)) for line in text.splitlines())
    )


def _goes_on(line: str) -> bool:
    """A short line with no colon and no bullet can be the next part of an address."""
    return (
        bool(line.strip())
        and ":" not in line
        and not re.match(r"\s*[-*•–—]", line)
        and not line.isupper()
        and len(line.split()) <= _MAX_NEXT_WORDS
    )


def without_address_lines(text: str, is_heading=lambda line: False) -> str:
    """The text without its address lines. An address can go on below an empty label
    ("Address:") and below a line with a comma at its end."""
    kept: list[str] = []
    left = 0  # how many next lines can still be a part of the address
    for line in text.splitlines():
        label = _LABEL_LINE.match(_lower(line))
        if has_address(line):
            if label and not (label.group(1) or "").strip():
                left = _MAX_NEXT_LINES
            else:
                left = max(left - 1, int(line.rstrip().endswith(",")))
            continue
        if left and _goes_on(line) and not is_heading(line):
            left -= 1
            continue
        left = 0
        kept.append(line)
    return "\n".join(kept)
