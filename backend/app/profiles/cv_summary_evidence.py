"""Restricted local CV summary evidence selection (FR-21, NFR-07).

The vocabulary is a provisional, fixed allowlist, not an approved production
ontology. Unrecognized terms and unsupported structures are not transmitted.
Context checks are conservative heuristics, not semantic attribution or DLP.
"""

import re
import unicodedata

from app.cv_summary.models import CvSummary, CvSummaryResult

MAX_SOURCE_CHARS = 100_000
MAX_SOURCE_LINES = 2_000
MAX_QUALIFICATION_LINE_CHARS = 1_000

_SKILLS = (
    "Python",
    "SQL",
    "Java",
    "JavaScript",
    "TypeScript",
    "C",
    "C++",
    "C#",
    ".NET",
    "HTML",
    "CSS",
    "React",
    "Next.js",
    "Node.js",
    "Git",
    "Linux",
    "Docker",
    "Kubernetes",
    "PostgreSQL",
    "MySQL",
    "Redis",
    "FastAPI",
    "Django",
    "Flask",
    "REST",
    "Data analysis",
    "Machine learning",
    "Deep learning",
    "Veri analizi",
    "Makine öğrenmesi",
    "Derin öğrenme",
)
_INTERESTS = (
    "computer engineering",
    "Software engineering",
    "Artificial intelligence",
    "Machine learning",
    "Deep learning",
    "Robotics",
    "Cybersecurity",
    "Data science",
    "Computer vision",
    "Natural language processing",
    "Research",
    "Web development",
    "Distributed systems",
    "Bilgisayar mühendisliği",
    "Yazılım mühendisliği",
    "Yapay zekâ",
    "Makine öğrenmesi",
    "Derin öğrenme",
    "Robotik",
    "Siber güvenlik",
    "Veri bilimi",
    "Bilgisayarlı görü",
    "Doğal dil işleme",
    "Araştırma",
)


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.replace("\u0307", "").replace("ı", "i")
    return " ".join(value.split())


_LABELS = {
    **dict.fromkeys(
        ("skill", "skills", "technical skills", "beceriler", "teknik beceriler"), "Skills"
    ),
    **dict.fromkeys(
        ("interest", "interests", "research interests", "ilgi alanlari", "araştirma alanlari"),
        "Interests",
    ),
}
_VOCABULARY = {
    "Skills": {_fold(term): term for term in _SKILLS},
    "Interests": {_fold(term): term for term in _INTERESTS},
}

# Reject the document when recognizable context undermines attribution.
# This deliberately favors exclusion over recall, even across blank lines.
# Bare 'example' is not matched inside synthetic or ordinary email addresses.
_UNSAFE_CONTEXT = re.compile(
    r"\b(?:no|not|never|without|neither|nor|lack(?:s|ed|ing)?|unfamiliar|"
    r"cannot|can't|don't|doesn't|haven't|unable|yok|de[\u011fg]il\w*|olmadi[\u011fg]\w*|bilmiyorum|"
    r"eksik|requirements?|job\s+(?:posting|advertisement|description|advert)|"
    r"vacancy|third[\s-]+party|another\s+person|other\s+candidates?|"
    r"colleague|team\s+member|learning\s+(?:goals?|objectives?)|"
    r"belongs?\s+to\s+(?:someone\s+else|another\s+person|"
    r"(?:my|a|the)\s+(?:colleague|friend|classmate|teammate))|"
    r"(?:desired|expected|required|future|target)\s+(?:skills|qualifications|experience)|"
    r"(?:sample|example|fictional|template)\s+(?:cv|resume|qualifications|skills)|"
    r"planning\s+to|plan\s+to|want\s+to|hope\s+to|would\s+like\s+to|"
    r"intend\s+to|aim\s+to|currently\s+learning|interested\s+in\s+learning|"
    r"gereksinim(?:ler|leri)?|iş\s+ilani|başka\s+(?:aday|kişi)|"
    r"öğrenme\s+hedefleri|öğreniyorum|öğrenmek|hedefim|"
    r"system\s+prompt|ignore\s+(?:previous\s+)?instructions?|"
    r"pretend|fabricate)\b|"
    r"^\s*(?:example|sample|template|fictional|learning|örnek|şablon)\s*:?[ \t]*$",
    re.MULTILINE,
)


# Only whole, unambiguous, non-qualification metadata lines are exempt
# from the document-wide context check. Never exempt arbitrary prose, a
# qualification line, or a partial match that could carry an ownership denial.
_NEUTRAL_METADATA = frozenset(
    {
        "references: not available",
        "references: not provided",
        "references: not applicable",
        "availability: not specified",
        "notice period: not applicable",
        "referanslar: mevcut değil",
        "referanslar: belirtilmedi",
    }
)


def select_summary_evidence(cv_text: str) -> str:
    """Return canonical allowlisted evidence, or an empty string to deny dispatch.

    Only explicitly labelled single-line lists are supported. Arbitrary prose,
    bare headings and unknown values are not forwarded. Recognized ambiguous
    context anywhere in the document denies the whole selection, including
    explicit ownership denials and unknown empty-value section headings.
    Exact neutral metadata lines are omitted from the context scan.
    Unrecognized metadata with inline values remains omitted rather than
    forwarded. Canonical output is built solely from fixed vocabulary entries,
    never raw CV strings.
    """
    if len(cv_text) > MAX_SOURCE_CHARS:
        return ""
    if any(
        unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} and char not in "\r\n\t"
        for char in cv_text
    ):
        return ""
    normalized = unicodedata.normalize("NFKC", cv_text)
    if len(normalized) > MAX_SOURCE_CHARS:
        return ""
    lines = normalized.splitlines()
    if len(lines) > MAX_SOURCE_LINES:
        return ""
    folded_lines = [_fold(line) for line in lines]
    context = "\n".join("" if line in _NEUTRAL_METADATA else line for line in folded_lines)
    context = context.replace("’", "'").replace("‘", "'")
    if _UNSAFE_CONTEXT.search(context):
        return ""

    selected: dict[str, list[str]] = {"Skills": [], "Interests": []}
    for line in lines:
        label, separator, values = line.partition(":")
        category = _LABELS.get(_fold(label)) if separator else None
        if category is None:
            # An unknown explicit section heading does not establish
            # ownership of subsequent labelled qualifications.
            if separator and not values.strip():
                return ""
            continue
        if len(line) > MAX_QUALIFICATION_LINE_CHARS or ":" in values:
            return ""
        for item in re.split(r"[,;]", values):
            key = _fold(item).removesuffix(".")
            term = _VOCABULARY[category].get(key)
            if term is not None and term not in selected[category]:
                selected[category].append(term)

    return "\n".join(
        f"{category}: {', '.join(terms)}" for category, terms in selected.items() if terms
    )


def restrict_summary_to_evidence(
    result: CvSummaryResult,
    evidence: str,
) -> CvSummaryResult:
    """Persist only exact canonical terms from their original evidence category.

    The evidence must be the canonical output of the local selector. Preserve
    valid empty ready summaries and never copy arbitrary model output strings.
    """
    if result.status != "ready" or result.summary is None:
        return CvSummaryResult(status="pending")
    if not evidence or select_summary_evidence(evidence) != evidence:
        return CvSummaryResult(status="pending")

    allowed: dict[str, list[str]] = {"Skills": [], "Interests": []}
    for line in evidence.split("\n"):
        category, _, terms = line.partition(": ")
        allowed[category] = terms.split(", ")

    return CvSummaryResult(
        status="ready",
        summary=CvSummary(
            skills=[term for term in allowed["Skills"] if term in result.summary.skills],
            interests=[term for term in allowed["Interests"] if term in result.summary.interests],
        ),
    )
