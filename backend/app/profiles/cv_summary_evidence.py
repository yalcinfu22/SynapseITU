"""Restricted local CV summary evidence selection (FR-21, NFR-07).

The vocabulary is the catalogue of skills and interests (``app.catalogue``). Only names of
its entries are transmitted: unrecognized terms and all other text of the CV stay here.

The selector reads sections. A heading ("TECHNICAL SKILLS", "Beceriler:", "Interests")
opens a section; the lists under it count until the next heading. Context checks are
conservative heuristics, not semantic attribution or DLP.
"""

import re
import unicodedata
from collections.abc import Iterator

from app.catalogue import ENTRIES, Kind, find
from app.cv_summary.models import CvSummary, CvSummaryResult

MAX_SOURCE_CHARS = 100_000
MAX_SOURCE_LINES = 2_000
MAX_QUALIFICATION_LINE_CHARS = 1_000


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.replace("̇", "").replace("ı", "i")
    return " ".join(value.split())


_KINDS: dict[str, Kind] = {"Skills": "skill", "Interests": "interest"}
_OTHER = "other"  # a section that gives no evidence

# The name of a heading, as a CV writes it. A heading can stand alone ("TECHNICAL SKILLS"),
# end with a colon, or carry its list on the same line ("Skills: Python, SQL").
_HEADINGS = {
    **dict.fromkeys(
        (
            "skill",
            "skills",
            "technical skills",
            "core skills",
            "programming languages",
            "skills & tools",
            "skills and tools",
            "technical skills & tools",
            "technical skills and tools",
            "tools",
            "technologies",
            "tech stack",
            "beceriler",
            "yetenekler",
            "programlama dilleri",
            "teknik beceriler",
            "teknik yetenekler",
            "yetkinlikler",
            "teknik yetkinlikler",
            "teknolojiler",
            "araçlar",
            "computer skills",
            "software skills",
            "programming skills",
            "it skills",
            "digital skills",
            "professional skills",
            "key skills",
            "hard skills",
            "laboratory skills",
            "engineering skills",
            "skills summary",
            "software",
            "software knowledge",
            "computer proficiency",
            "core competencies",
            "competencies",
            "areas of expertise",
            "bilgisayar becerileri",
            "bilgisayar bilgisi",
            "bilgisayar programları",
            "yazılım becerileri",
            "yazılım bilgisi",
            "mesleki beceriler",
            "laboratuvar becerileri",
            "kullandığım programlar",
            "programlar",
            "bilgi ve beceriler",
            "beceri ve yetenekler",
            "bilgisayar yetkinlikleri",
        ),
        "Skills",
    ),
    **dict.fromkeys(
        (
            "interest",
            "interests",
            "research interests",
            "areas of interest",
            "ilgi alanları",
            "ilgi alanlarım",
            "araştırma alanları",
            "araştırma ilgi alanları",
            "academic interests",
            "araştırma ilgileri",
            "akademik ilgi alanları",
            "hobbies and interests",
            "interests and hobbies",
        ),
        "Interests",
    ),
    **dict.fromkeys(
        (
            "education",
            "experience",
            "work experience",
            "professional experience",
            "projects",
            "selected projects",
            "certifications",
            "certificates",
            "courses",
            "coursework",
            "languages",
            "references",
            "additional",
            "additional information",
            "awards",
            "honors",
            "publications",
            "summary",
            "profile",
            "objective",
            "about me",
            "contact",
            "hobbies",
            "activities",
            "volunteering",
            "notice period",
            "availability",
            "eğitim",
            "deneyim",
            "iş deneyimi",
            "projeler",
            "seçili projeler",
            "sertifikalar",
            "dersler",
            "diller",
            "yabancı diller",
            "referanslar",
            "ek bilgiler",
            "ödüller",
            "yayınlar",
            "özet",
            "profil",
            "hakkımda",
            "iletişim",
            "hobiler",
            "etkinlikler",
            "gönüllülük",
            "language skills",
            "yabancı dil becerileri",
            "dil becerileri",
            "yabancı dil",
            "soft skills",
            "kişisel özellikler",
        ),
        _OTHER,
    ),
}
_HEADINGS = {_fold(name): section for name, section in _HEADINGS.items()}
# In a skills section, "Languages: Python, Java" and "Soft skills: teamwork" are sub-labels: the
# section goes on after them. As a heading they stand alone, with no colon.
_SUB_LABELS = frozenset(
    _fold(name)
    for name in (
        "languages",
        "diller",
        "language skills",
        "yabancı dil becerileri",
        "dil becerileri",
        "yabancı dil",
        "soft skills",
        "kişisel özellikler",
    )
)

# The document is not the person's own CV, or it carries an instruction for the model.
# One match anywhere denies the whole document.
_NOT_OWN_DOCUMENT = re.compile(
    r"\b(?:job\s+(?:posting|advertisement|description|advert|requirements?)|"
    r"vacancy|third[\s-]+party|another\s+person|other\s+candidates?|"
    r"belongs?\s+to\s+(?:someone\s+else|another\s+person|"
    r"(?:my|a|the)\s+(?:colleague|friend|classmate|teammate))|"
    r"not\s+my\s+(?:own\s+)?(?:qualifications?|skills?|cv|resume)|"
    r"bana\s+ait\s+de[ğg]il\w*|"
    r"(?:desired|expected|required|future|target)\s+(?:skills|qualifications|experience)|"
    r"(?:sample|example|fictional|template)\s+(?:cv|resume|qualifications|skills)|"
    r"learning\s+(?:goals?|objectives?)|öğrenme\s+hedefleri|"
    r"iş\s+ilani|başka\s+(?:aday|kişi)|"
    r"system\s+prompt|ignore\s+(?:previous\s+)?instructions?|"
    r"pretend|fabricate)\b|"
    r"^\s*(?:example|sample|template|fictional|learning|örnek|şablon)\s*:?[ \t]*$",
    re.MULTILINE,
)

# A doubt about whose qualification it is, or whether the person has it. In a section that
# gives evidence it takes its sentence away. In a heading it denies the document. In the text
# of another section ("did not need a new database") it says nothing about the lists.
_DOUBT = re.compile(
    r"\b(?:no|not|never|without|neither|nor|lack(?:s|ed|ing)?|unfamiliar|"
    r"cannot|can't|don't|doesn't|haven't|unable|yok|de[ğg]il\w*|olmadi[ğg]\w*|"
    r"bilmiyorum|eksik|requirements?|gereksinim(?:ler|leri)?|"
    r"colleague|team\s+member|planning\s+to|plan\s+to|want\s+to|hope\s+to|"
    r"would\s+like\s+to|intend\s+to|aim\s+to|currently\s+learning|"
    r"interested\s+in\s+learning|öğreniyorum|öğrenmek|hedefim)\b"
)

# Whose skills are they? The patterns read folded text (``_fold``: "ı" is "i").
_QUALIFICATION = (
    r"(?:qualifications?|skills?|competenc(?:y|ies)|abilities|experience|education|"
    r"credentials|interests)"
)
_PERSON = r"(?:colleague|co-?worker|friend|classmate|team[\s-]?mate|team\s+member|roommate)"
_RELATED = r"(?:brother|sister|cousin|partner|supervisor|manager|mentor|boss|teacher)"
_ANOTHER = (
    rf"(?:(?:my|our|a|the|another)\s+(?:{_PERSON}|{_RELATED})|someone\s+else|another\s+person)"
)
_ANOTHER_TR = r"(?:(?:arkada[şs]|meslekta[şs]|karde[şs]|kuzen|dani[şs]man)(?:[iu]m)?|ba[şs]kasi|ba[şs]ka\s+biri)"
# (a) A pointer to a list of skills: "the following skills", "the skills listed below", "bu
# beceriler", or a sentence that starts with the skills ("These are ...", "The skills ...").
# Before a colon it is a heading with its own scope, not a statement.
_SKILL = rf"(?:{_QUALIFICATION}|technolog(?:y|ies)|tools?)"
_SKILL_TR = r"(?:beceri|yetene[kğg]|yetkinli[kğg]|niteli[kğg]|deneyim|teknoloji|araç)\w*"
_POINTER = re.compile(
    rf"\b(?:these|those|the\s+(?:following|above|listed))\s+(?:technical\s+)?{_SKILL}\b(?!\s*:)|"
    rf"\b{_SKILL}(?:\s+\w+){{0,5}}\s+(?:below|above)\b(?!\s*:)|"
    r"\b(?:these|those|the\s+following)\s*[.!]?$|"
    r"^\W*(?:here\s+(?:is|are)|these|those|they|below|above|the\s+(?:following|above)|"
    rf"{_ANOTHER}'s\s+(?:technical\s+)?{_SKILL})\b(?!\s*:)|"
    # with no full stop it is a heading ("Skills I do not have"), see ``_excludes_skills``
    rf"^\W*(?:the\s+)?(?:technical\s+)?{_SKILL}\b(?!\s*:).*[.!]$|"
    rf"\b(?:bu|şu|aşa[ğg]idaki|yukaridaki)\s+(?:teknik\s+)?{_SKILL_TR}(?!\s*:)|"
    rf"\b{_SKILL_TR}(?:\s+\w+){{0,3}}\s+(?:aşa[ğg]ida|yukarida)\w*|"
    rf"^\W*(?:bunlar|aşa[ğg]idakiler|yukaridakiler|{_SKILL_TR})\b(?!\s*:)"
)
# (b) A reason why the skills are not the person's: they are not known, only wanted, asked by
# an employer, or they are the skills of another person.
_LEARN = r"(?:learn|study|gain|acquire|master)\b(?!\s+(?:new|more|how|about)\b)"
_AGAINST = re.compile(
    # not known
    r"\bknow(?:s)?\s+(?:absolutely\s+)?nothing\s+(?:about|of)\b|"
    rf"\bnot\s+(?:mine|my\s+own|my\s+{_QUALIFICATION})\b|\b(?:not|don't|doesn't)\s+belong\s+to\s+me\b|"
    r"(?<!\bwere\s)(?<!\bare\s)\b(?:not|never|cannot|can't|don't|haven't|didn't)\s+(?:(?!only\b)\w+\s+){0,2}?"
    r"(?:have|know|use|used|learn(?:ed|t)?|master(?:ed)?|worked|familiar|experienced)\b|"
    r"\b(?:no|without)\s+(?:\w+\s+)?(?:experience|knowledge)\b|\bnone\s+of\b|"
    r"\b(?:lack(?:s|ed|ing)?|missing|unfamiliar)\b|"
    r"\b(?:bana\s+ait|benim|sahip)\s+de[ğg]il|\bbana\s+ait\s+olmayan\b|"
    rf"\bbenim\s+{_SKILL_TR}\s+de[ğg]il|"
    rf"\b(?:bende|henüz|hiç|\w+[iu]m|{_SKILL_TR})\s+yok\b|\bbilm(?:iyor|em|ez)\w*|"
    r"\b(?:ö[ğg]ren|kullan|edin|kazan|çaliş)m[ea]di\w*|"
    # only wanted
    r"\bsahip\s+olmayi\s+(?:umuyor|isti|planli|hedefli)\w*|"
    rf"\b(?:want|hope|hoping|plan|planning|like|aim|goal|intend|wish|need|going)(?:\s+\w+)?\s+to\s+"
    rf"(?:\w+\s+)?{_LEARN}\b|\bwill\s+(?:\w+\s+)?{_LEARN}\b|\b{_SKILL}\s+to\s+{_LEARN}\b|"
    r"\b(?:am|still|currently|started|interested\s+in)\s+learning\b|"
    r"(?<!machine\s)(?<!deep\s)\blearning\s+(?:these|those|the)\b|"
    r"\bö[ğg]ren(?:iyorum|ece[ğg]im)\b|"
    r"\b(?:ö[ğg]renme|kazanma|edinme)(?:k|yi)\s+(?:isti|iste|planl|hedefl|düşün)\w*|"
    # asked by an employer
    r"\b(?:required|needed|expected|wanted)\s+(?:for|by)\b|\bcandidates?\s+(?:must|should)\b|"
    r"(?<!\bmy\s)\b(?:employer|company|job|position|role|posting)\s+(?:\w+\s+)?"
    r"(?:requires?|expects?|needs?|wants?)\b|"
    r"\b(?:işveren|şirket|firma|ilan|pozisyon)\w*\s+(?:\w+\s+){0,3}?(?:bekli|isti|isteni|ariyor|araniyor|gerek)\w*|"
    rf"\b(?:istenen|beklenen|aranan|gereken)\s+{_SKILL_TR}|"
    r"\biş\s+için\s+gerek\w*|"
    # of another person
    rf"\b{_ANOTHER}\s+(?:is|was)\s+the\s+one\s+(?:who|that)\s+(?:uses?|knows?|has)\b|"
    rf"\b{_ANOTHER_TR}(?:in|un)d[iu]r\b|"
    rf"\b{_ANOTHER}s?\s+(?:\w+\s+)?(?:(?:has|have|had)\s+(?:all\s+(?:of\s+)?)?(?:these|those|the|below)|"
    r"knows?|uses?|is\s+(?:skilled|experienced|good))\b|"
    rf"\b{_SKILL}\s+(?:that\s+|which\s+)?{_ANOTHER}\s+(?:has|knows|uses)\b|"
    rf"\b(?:belongs?\s+to|provided\s+by|{_SKILL}\s+of|those\s+of|is|are)\s+{_ANOTHER}\b|"
    rf"\b{_ANOTHER}'s\s+(?:technical\s+)?{_SKILL}\b|"
    rf"\b{_ANOTHER_TR}n?in\s+(?:teknik\s+)?(?:{_SKILL_TR}|bildi[ğg]i|kullandi[ğg]i|sahip)|"
    rf"\b{_ANOTHER_TR}n?a\s+ait(?:tir)?\b|"
    rf"\b{_ANOTHER_TR}\s+(?:\w+\s+){{0,3}}?(?:sahip|biliyor|bilir|kullaniyor|kullanir)\b"
)
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…;])\s+")
_OTHER_PERSON = re.compile(
    rf"\b(?:{_PERSON}|someone\s+else|another\s+person)(?:'s|s'?)?\b|"
    r"\b(?:arkada[şs]|meslekta[şs])\w*|\bba[şs]ka(?:si|\s+biri)\w*"
)
_ONLY_A_PERSON = re.compile(
    r"(?:(?:my|our|a|an|the|another|former|bir|eski|iş|okul|takim|sinif)\s+)*"
    rf"(?:{_OTHER_PERSON.pattern})"
)
_NAMES_QUALIFICATION = re.compile(
    r"\b(?:skills?|qualifications?|beceri\w*|yetene[kğg]\w*|yetkinli[kğg]\w*|niteli[kğg]\w*)\b"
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

_BULLET = re.compile(r"^\s*(?:[-*•·▪○‣–—]+|\d{1,2}[.)])\s+")
_ITEM_BREAK = re.compile(r"[,;|•·()]")
_PART_BREAK = re.compile(r"\s*(?:/|&|\band\b|\bve\b)\s*")
_ENDS_SENTENCE = re.compile(r"[.!?…]['\")\]]?\s*$")
_VERSION = re.compile(r"\s+v?\d+(?:\.\d+)*\+?$")
_LIST_SEPARATOR = re.compile(r"[,;|•·]")
# Single capital letters with a space between them: "S K I L L S".
_SPACED_LETTERS = re.compile(r"[A-ZÇĞİÖŞÜ&](?:\s+[A-ZÇĞİÖŞÜ&]){2,}")
_JOINED_HEADINGS = {name.replace(" ", ""): name for name in _HEADINGS}
_MAX_HEADING_WORDS = max(len(name.split()) for name in _HEADINGS)
_MAX_SPELLING_WORDS = max(len(s.split()) for term in ENTRIES for s in term.spellings)


def _fold_lines(text: str) -> str:
    folded = "\n".join(_fold(line) for line in text.splitlines())
    return folded.replace("’", "'").replace("‘", "'")


def _explicit_skills(text: str) -> str | None:
    """Keep a complete affirmative list before a narrowly scoped, terminal denial.

    Require a named, distinct catalogue skill in the denial. A bare "no experience"
    could refer to the entire list. Never accept a substring of a sentence.
    """
    if len(text) > MAX_QUALIFICATION_LINE_CHARS:
        return None
    items = [part.strip() for part in _fold(text).split(",")]
    if len(items) < 2:
        return None
    tail = items.pop()
    denial = re.fullmatch(r"no (?:prior )?(.+) experience[.]", tail)
    if not denial:
        denial = re.fullmatch(r"(.+) bilgim yok[.]", tail)
        if not denial or len(items) != 1 or not items[0].endswith(" biliyorum"):
            return None
        items[0] = items[0].removesuffix(" biliyorum")
    denied = find("skill", denial[1])
    if denied is None:
        return None
    names = []
    for item in items:
        term = find("skill", item)
        if term is None or term == denied:
            return None
        names.append(term.name)
    return ", ".join(names)


def _wrapped_term(kind: Kind, prior: str, line: str) -> str | None:
    """Only join two unrecognized fragments at a real word boundary in a spelling."""
    if max(len(prior), len(line)) > MAX_QUALIFICATION_LINE_CHARS or ":" in prior + line:
        return None
    left = _ITEM_BREAK.split(prior)[-1].strip()
    right = _ITEM_BREAK.split(line)[0].strip().removesuffix(".")
    if not left or not right or find(kind, left) or find(kind, right):
        return None
    joined = _fold(f"{left} {right}")
    term = find(kind, joined)
    if term and any(_fold(spelling) == joined for spelling in term.spellings):
        return term.name
    return None


def _sentences(text: str) -> Iterator[str]:
    """The sentences of the text, folded. A sentence can go over a line end of the PDF: the next
    line goes on with it when it starts with a small letter."""
    block = ""
    for line in text.splitlines():
        line = line.strip()
        if block and line[:1].islower() and heading_section(line) is None:
            block += " " + line
            continue
        yield from _SENTENCE_BREAK.split(_fold_lines(block))
        block = line
    yield from _SENTENCE_BREAK.split(_fold_lines(block))


# Here "my friend" receives instruction. Do not exempt any other clause.
_TEACHING = re.compile(
    rf"i (?:taught|trained) {_ANOTHER} to use (?:these|those) (?:technical )?{_SKILL}[.]?"
)


def denies_ownership(text: str) -> bool:
    """One sentence of the text points at a list of skills and gives a reason why they are not
    the person's: "These skills are not mine.", "My colleague has these skills.", "I want to
    learn the following skills.", "Bu beceriler bende yok." It reads words, not the meaning."""
    return any(
        _POINTER.search(s) and _AGAINST.search(s) and not _TEACHING.fullmatch(s.strip())
        for s in _sentences(text)
    )


def names_another_person(line: str) -> bool:
    """The label of the line (the text before a colon) names another person as the owner of
    what follows: "Colleague:", "Friend: Java", "Arkadaşımın becerileri:"."""
    label, separator, _ = _fold_lines(line).partition(":")
    return (
        bool(separator)
        and _OTHER_PERSON.search(label) is not None
        and (
            _ONLY_A_PERSON.fullmatch(label.strip(" -–—*•")) is not None
            or _NAMES_QUALIFICATION.search(label) is not None
        )
    )


def _excludes_skills(line: str, folded: str) -> bool:
    """A heading with no colon that takes skills away: "Skills I do not have"."""
    return (
        len(line.split()) <= 6
        and _ENDS_SENTENCE.search(line) is None
        and _ITEM_BREAK.search(line) is None
        and ":" not in line
        and _NAMES_QUALIFICATION.search(folded) is not None
    )


def _heading(line: str) -> tuple[str | None, str]:
    """The section that this line opens, and the list on the same line.

    A known heading name alone on the line, or before a colon, is a heading. All other
    lines open nothing.
    """
    label, separator, values = line.partition(":")
    section = _HEADINGS.get(_fold(label).strip(" -–—_=*#"))
    if section is None or (not separator and values):
        return None, ""
    return section, values


def has_doubt(line: str) -> bool:
    """A word of doubt is in this line, or its label names another person ("Friend: ..."): the
    rule that takes a sentence of evidence away."""
    return _DOUBT.search(_fold_lines(line)) is not None or names_another_person(line)


def heading_section(line: str) -> str | None:
    """The section that a heading alone on its line opens: "Skills", "Interests" or "other".
    None for a line that is not a known heading, or that carries its list on the line."""
    section, values = _heading(line)
    return None if section is None or values.strip() else section


def _looks_like_heading(line: str) -> bool:
    """A short line with no small letter, no comma and no colon: a heading that is not in the
    table ("VOLUNTEERING"). It ends the section."""
    text = line.strip()
    letters = [c for c in text if c.isalpha()]
    return (
        len(letters) >= 3
        and not any(c.islower() for c in letters)
        and "," not in text
        and ":" not in text
        and len(text.split()) <= 6
    )


def tag_texts(kind: Kind, line: str) -> list[str]:
    """The items of a line of tags with only spaces between them ("Python Java React"), as the
    line writes them.

    Every word must be a part of an entry, the longest spelling first. One other word and the
    line gives nothing: so a sentence never counts.
    """
    words = line.split()
    tags: list[str] = []
    start = 0
    while start < len(words):
        for size in range(min(_MAX_SPELLING_WORDS, len(words) - start), 0, -1):
            tag = " ".join(words[start : start + size])
            if find(kind, tag) is not None:
                tags.append(tag)
                start += size
                break
        else:
            return []
    return tags


def _tags(kind: Kind, line: str) -> list[str]:
    """The catalogue names of the items of a line of tags."""
    return [term.name for tag in tag_texts(kind, line) if (term := find(kind, tag)) is not None]


def with_heading_form(line: str, doubt: bool) -> str:
    """The line in a form that ``_heading`` reads, for two layouts of a PDF:

    - a heading with a space between its letters ("S K I L L S");
    - a row of a table: a known heading in capital letters and its text on one line ("SKILLS
      Python, Java"). A skills or interests row must be a list with an entry of the catalogue,
      and have no doubt. A row of another section ("EXPERIENCE Intern ...") ends a section.

    All other lines stay as they are.
    """
    if _SPACED_LETTERS.fullmatch(line):
        joined = "".join(line.split())
        return _JOINED_HEADINGS.get(_fold(joined), joined)
    words = line.split()
    for size in range(min(_MAX_HEADING_WORDS, len(words) - 1), 0, -1):
        label = " ".join(words[:size])
        section = _HEADINGS.get(_fold(label))
        if section is None or not label.isupper():
            continue
        values = " ".join(words[size:]).strip(" -–—|")
        if section == _OTHER:
            is_row = ":" not in line and not _looks_like_heading(line)
        else:
            is_row = (
                not doubt
                and _LIST_SEPARATOR.search(values) is not None
                and bool(_entries(_KINDS[section], values))
            )
        return f"{label}: {values}" if is_row else line
    return line


def _entries(kind: Kind, line: str) -> list[str]:
    """The catalogue names of the items of one list line. Text that is no entry gives nothing."""
    if ":" not in line and not _ITEM_BREAK.search(line) and (tags := _tags(kind, line)):
        return tags
    _, separator, values = line.partition(":")
    text = values if separator else line  # "Languages: Python, Java": the sub-label is not read
    names: list[str] = []
    for item in _ITEM_BREAK.split(text):
        item = item.strip().removesuffix(".")
        if not item:
            continue
        for candidate in (item, _VERSION.sub("", item)):
            term = find(kind, candidate)
            if term is not None:
                names.append(term.name)
                break
        else:
            # "HTML/CSS", "Git & GitHub": each part must be an entry by itself.
            names.extend(
                term.name
                for part in _PART_BREAK.split(item)
                if (term := find(kind, _VERSION.sub("", part.strip()))) is not None
            )
    return names


def _select(cv_text: str, left_out: set[int] | None = None) -> str | None:
    """The canonical catalogue evidence; None when the whole document is denied.

    ``left_out`` gets the numbers of the lines from a heading such as "Colleague:" in a section
    to the next known heading.

    A skills or interests heading opens a section, with or without a colon, alone on its line
    or with its list on the same line. The lists of the section count until the next
    heading: one item on a line, items with commas, lines with a sub-label
    ("Languages: Python, Java"), and a line of tags with only spaces between them. Prose and
    text outside these sections are never read.

    For a list ending in a separate denial of a named skill, _explicit_skills can
    retain the affirmative items. Otherwise a doubt in a section takes its sentence
    away: the line with the doubt, and the lines after it until the sentence ends, a bullet,
    an empty line or a heading. The other lines of the section stay. A heading in a section
    with a doubt or another person ("Skills I do not have:", "Colleague:") takes away all that
    follows, until the next known heading.
    A statement that the skills are not the person's own (``denies_ownership``) denies the
    whole document, before or after the lists.
    A sign that the document is not the person's own CV, an instruction for the model, a
    heading with a doubt, a line of a section that is too long or a control character denies
    the whole document. Canonical output is built solely from catalogue names, never raw CV
    strings.
    """
    if len(cv_text) > MAX_SOURCE_CHARS:
        return None
    if any(
        unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} and char not in "\r\n\t"
        for char in cv_text
    ):
        return None
    normalized = unicodedata.normalize("NFKC", cv_text)
    if len(normalized) > MAX_SOURCE_CHARS:
        return None
    lines = normalized.splitlines()
    if len(lines) > MAX_SOURCE_LINES:
        return None
    folded_lines = [_fold(line) for line in lines]
    context = "\n".join("" if line in _NEUTRAL_METADATA else line for line in folded_lines)
    context = context.replace("’", "'").replace("‘", "'")
    if _NOT_OWN_DOCUMENT.search(context) or denies_ownership(normalized):
        return None

    # (section, its lines)
    sections: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    previous = ""  # immediately preceding eligible list line for a wrapped item
    one_block = False  # the section came with its list on the heading line ("Skills: a, b")
    open_doubt = False  # a sentence of doubt goes on in the next line
    blocked: Kind | None = None  # the kind of a section with a heading like "Colleague:" in it
    for number, (raw, folded) in enumerate(zip(lines, folded_lines, strict=True)):
        line = _BULLET.sub("", raw).strip()
        prior, previous = previous, ""
        bullet = line != raw.strip()
        doubt = has_doubt(line)
        if not bullet:
            line = with_heading_form(line, doubt)
        if current is not None and one_block and not line:
            # A list that started on its heading line ends at the first empty line. The text
            # after it is not a part of the list.
            current = None
        section, values = _heading(line)
        kind = _KINDS[sections[-1][0]] if current is not None else blocked
        if (
            section == _OTHER
            and kind == "skill"
            and ":" in line
            and _fold(line.partition(":")[0]) in _SUB_LABELS
        ):
            section = None
        if section in _KINDS and kind == _KINDS[section] and values.strip():
            # "Tools: Git, Docker" in a skills section is a sub-label of that section.
            section = None
        if blocked is not None:
            # Only a known heading of another kind, or one with no colon, ends the block. A
            # sub-label of the section ("Tools:", "Languages: Java") does not.
            if section is None or (":" in line and _KINDS.get(section) == blocked):
                if left_out is not None:
                    left_out.add(number)
                continue
            blocked = None
        excludes = doubt and not bullet and _excludes_skills(line, folded)
        if kind is not None and section is None and doubt and (line.endswith(":") or excludes):
            blocked = kind
            current = None
            if left_out is not None:
                left_out.add(number)
            continue
        unknown_heading = section is None and (
            ((line.endswith(":") or excludes) and current is None)
            # Items in capital letters on their line ("SQL", "SQL CSS") are not a heading.
            or (
                not bullet and _looks_like_heading(line) and (kind is None or not _tags(kind, line))
            )
        )
        if section == "Skills" and doubt and (positive := _explicit_skills(values)):
            values = positive
            doubt = False
        if section is not None or unknown_heading:
            if doubt and (unknown_heading or section != _OTHER):
                # "Skills I do not have:" says something about the lists below it.
                return None
            current = None
            open_doubt = False
            if section in _KINDS:
                current = [values] if values.strip() else []
                previous = values
                one_block = bool(values.strip())
                sections.append((section, current))
            continue
        if current is None or not line:
            open_doubt = False
            continue
        if bullet:
            open_doubt = False  # each bullet is one item
        if kind == "skill" and doubt and not open_doubt and (positive := _explicit_skills(line)):
            current.append(positive)
            continue
        if doubt or open_doubt:
            # A doubt takes away its sentence, not its section: this line, and the lines
            # after it until the sentence ends ("I have no experience / with Kubernetes.").
            if len(line) > MAX_QUALIFICATION_LINE_CHARS:
                return None
            open_doubt = _ENDS_SENTENCE.search(line) is None
            continue
        if prior and not bullet and kind and (wrapped := _wrapped_term(kind, prior, line)):
            current.append(wrapped)
        current.append(line)
        previous = line

    selected: dict[str, list[str]] = {"Skills": [], "Interests": []}
    for section, body in sections:
        for line in body:
            if len(line) > MAX_QUALIFICATION_LINE_CHARS:
                return None
            for name in _entries(_KINDS[section], line):
                if name not in selected[section]:
                    selected[section].append(name)

    return "\n".join(
        f"{category}: {', '.join(terms)}" for category, terms in selected.items() if terms
    )


def select_summary_evidence(cv_text: str) -> str:
    """Return canonical catalogue evidence, or an empty string to deny dispatch.

    The empty string has two causes: the document is denied, or it is the person's own CV
    with no supported list. ``summary_document_denied`` tells them apart.
    """
    return _select(cv_text) or ""


def summary_document_denied(cv_text: str) -> bool:
    """The whole document is denied: nothing of it goes to a model.

    It is not the person's own CV, it has an instruction for the model, a heading with a
    doubt, a line of a section that is too long, a control character, or it is too large.
    A CV with no skills or interests section is not denied: it only has no list.
    """
    return _select(cv_text) is None


def without_blocked_lines(cv_text: str) -> str:
    """The text without the lines that a heading in a skills or interests section gives to
    another person or takes away ("Colleague:", "Skills I do not have:"). For a text that is
    not denied."""
    left_out: set[int] = set()
    _select(cv_text, left_out)
    if not left_out:
        return cv_text
    lines = unicodedata.normalize("NFKC", cv_text).splitlines()
    return "\n".join(line for number, line in enumerate(lines) if number not in left_out)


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
