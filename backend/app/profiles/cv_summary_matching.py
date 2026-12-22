"""What the local model reads of a CV, and what is kept of its answer (FR-21, NFR-07, NFR-23).

The second call of the CV summary gives a short paragraph (``highlights``) and the interests
that the whole CV shows. This module is the code on the two sides of that call:

- ``prepare_matching_text`` makes the text that the model reads: the CV text without contact
  data, home addresses, the name of the student, ID numbers, links, grades, private lines, university names,
  persons with a title, the references, and the lines under a heading of another person.
- ``with_matching`` checks the answer and adds what passes to the summary. A sentence of the
  paragraph is kept only with no personal data, with numbers and judgement words that the CV
  has, and with words that are mostly words of the CV. An interest is kept only when it is an
  entry of the catalogue and its quote is in the CV, word for word, on a line with no doubt.

Limits. The checks compare words: they do not prove that a sentence is true. A given name
alone, the name of another person and the name of a company are not all found: the prompt
forbids them, and the references are cut. Abbreviations of universities ("ITU") stay.
"""

import re

from app.catalogue import find
from app.cv_summary.address import has_address, without_address_lines
from app.cv_summary.models import (
    MAX_HIGHLIGHT_CHARS,
    MAX_INFERRED_INTERESTS,
    CvSummary,
    MatchingAnswer,
)
from app.cv_summary.privacy import REDACTED, minimize_cv_text
from app.cv_summary.validation import has_instruction
from app.profiles.cv_summary_evidence import (
    _fold,
    has_doubt,
    heading_section,
    without_blocked_lines,
)
from app.redaction import REMOVED, remove_contacts
from app.text import STOPWORDS, fold

# The model has a context of 4,096 tokens on the supported local server. The bound leaves
# room for the system prompt and the answer; it is an estimate from two measured CVs.
MAX_MATCHING_CHARS = 8_000
# The largest share of the words of a sentence that are not words of the CV. Measured on
# 20 paragraphs of the local model for 10 invented CVs: at most 0.25 for a paragraph in the
# language of the CV, 0.82 for a paragraph in another language.
MAX_UNGROUNDED_SHARE = 0.30
MIN_HIGHLIGHT_WORDS = 5

_WORD = re.compile(r"[^\W\d_]+")
_PLAIN_WORD = re.compile(r"[^\W_]+")
_CHECK_WORD = re.compile(r"[a-z0-9+#]+")
_SUFFIX = re.compile(r"['’]\w+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_LONG_NUMBER = re.compile(r"\d{7,}")  # a student number or an identity number; a year stays
# A small letter after the point goes on with the sentence ("4. sınıf"); so do a title and a
# degree ("Dr. Kemal", "B.Sc. Computer Engineering").
_SENTENCE_END = re.compile(
    r"(?<=[.!?])(?<!\bProf\.)(?<!\bDr\.)(?<!\bDoç\.)(?<!\bYrd\.)(?<!\bÖğr\.)(?<!\bSc\.)"
    r"(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bSn\.)\s+(?![a-zçğıöşü])"
)
# "()" and a bracket that lost its text and its end ("(,").
_EMPTY_BRACKETS = re.compile(r"\(\s*(?:\)|(?=[,;.:|]|$))")
_REPEATED_SEPARATOR = re.compile(r"([,;|·:])(?:\s*[,;|·])+")
_LINE_START = re.compile(r"^(\s*[-*•–—]\s+)?[\s,;|·:]+")
_SEPARATORS = " \t|,;:/·•()[]-–—"

# A host name with a known ending, with or without a path. The endings are in small letters:
# "ASP.NET" is not a link. A catalogue entry with a dot ("asp.net") is not a link.
_LINK = re.compile(
    r"\b(?:[\w-]+\.)+(?:com|org|net|edu|io|dev|me|app|ai|co|tr|de|uk)\b(?:/[^\s,;|)]*)?"
)
_GRADE = re.compile(
    r"\b(?:c?gpa|(?:genel\s+)?not\s+ortalamas[ıi]|agno|gano)\s*[:=]?\s*"
    r"\d[.,]\d{1,2}(?:\s*/\s*\d(?:[.,]\d{1,2})?)?",
    re.IGNORECASE,
)
# The name of a university: the capital words before the word, or "University of ...".
_UNIVERSITY = re.compile(
    r"(?:\b[A-ZÇĞİÖŞÜ][\w.&'’-]*\s+){1,4}"
    r"(?:University|UNIVERSITY|Üniversitesi|ÜNİVERSİTESİ|Universität|UNIVERSITÄT|"
    r"Institute\s+of\s+Technology|INSTITUTE\s+OF\s+TECHNOLOGY|"
    r"Teknoloji\s+Enstitüsü|TEKNOLOJİ\s+ENSTİTÜSÜ)\b"
    r"|\b(?:University|UNIVERSITY)\s+(?:of|OF)(?:\s+[A-ZÇĞİÖŞÜ][\w-]*){1,3}"
)
# A person with a title in the CV text ("Prof. Dr. Ahmet Ornek"): the title and the name.
_TITLED_PERSON = re.compile(
    r"\b(?:(?:Prof|Dr|Doç|Yrd|Öğr|Mr|Mrs|Ms|Sn)\.(?:\s*(?:Dr|Öğr|Gör|Üyesi)\.?)*\s*"
    r"|(?:Professor|Profesör|Doçent|Sayın)\s+)"
    r"[A-ZÇĞİÖŞÜ][\w'’-]*(?:\s+[A-ZÇĞİÖŞÜ][\w'’-]*){0,2}"
)
_PERSON_TITLE = re.compile(
    r"\b(?:Prof|Dr|Doç|Yrd|Öğr|Mr|Mrs|Ms|Sn)\.\s*[A-ZÇĞİÖŞÜ]"
    r"|\b(?:Professor|Profesör|Doçent|Sayın)\s+[A-ZÇĞİÖŞÜ]"
)
# Lines of private data that the contact removal does not know. Matched on the folded line.
_PRIVATE_LINE = re.compile(
    r"^\W*(?:place of birth|birth ?place|doğum yeri|nationality|citizenship|uyruk|uyruğu|"
    r"marital status|medeni (?:hali|durumu?)|gender|cinsiyet|"
    r"military(?: service)?(?: status)?|askerlik(?: durumu)?|"
    r"driving licen[cs]e|ehliyet|sürücü belgesi|t\.?c\.?(?: kimlik)?(?: no| numarasi)?|"
    r"c?gpa|(?:genel )?not ortalamasi|agno|gano)\s*[:\-–]"
)
_REFERENCES = re.compile(r"^\W*(?:references?|referees|referanslar(?:im)?)\s*(?::(.*))?$")
# A judgement about the student. It is kept only when the CV itself has the word.
_JUDGEMENT = re.compile(
    r"\b(?:strong|excellent|expert|experienced|skilled|proficient|passionate|outstanding|"
    r"talented|exceptional|senior|güçlü|uzman|deneyimli|yetkin|tutkulu|üstün|başarılı)\w*",
    re.IGNORECASE,
)


def _name_words(account_name: str) -> tuple[str, ...]:
    return tuple(_fold(word) for word in _WORD.findall(account_name) if len(word) >= 2)


def _name_spans(text: str, names: tuple[str, ...]) -> list[tuple[int, int]]:
    """Where the text has the name: two or more name words side by side, or the surname.

    A given name alone is not a hit: "Can" and "Deniz" are also common words.
    """
    if not names:
        return []
    known = set(names)
    surname = names[-1] if len(names) > 1 else None
    words = [(m.start(), m.end(), _fold(m.group())) for m in _WORD.finditer(text)]
    spans = []
    i = 0
    while i < len(words):
        if words[i][2] not in known:
            i += 1
            continue
        j = i
        while (
            j + 1 < len(words)
            and words[j + 1][2] in known
            and not text[words[j][1] : words[j + 1][0]].strip(" .\t")
        ):
            j += 1
        if j > i or words[i][2] == surname:
            spans.append((words[i][0], words[j][1]))
        i = j + 1
    return spans


def _without_name(line: str, names: tuple[str, ...]) -> str | None:
    """The line without the name. None for the name line: all its words are name words."""
    if not names:
        return line
    words = [_fold(word) for word in _WORD.findall(line)]
    if words and set(words) <= set(names):
        return None
    for start, end in reversed(_name_spans(line, names)):
        line = line[:start] + REDACTED + line[end:]
    return line


def _is_link(match: re.Match[str]) -> bool:
    return find("skill", match.group()) is None


def _without_links(line: str) -> str:
    return _LINK.sub(lambda m: REDACTED if _is_link(m) else m.group(), line)


def _without_marker(line: str) -> str:
    """The line without the marker of a removed part, and with no separator left alone. A model
    that sees the marker copies it."""
    if REDACTED not in line:
        return line
    line = _EMPTY_BRACKETS.sub(" ", line.replace(REDACTED, " "))
    line = _REPEATED_SEPARATOR.sub(r"\1", re.sub(r"\s+([,;.:)])", r"\1", line))
    line = _LINE_START.sub(lambda match: match.group(1) or "", line)
    return re.sub(r"\s+", " ", line).rstrip(" ,;|·")


def prepare_matching_text(cv_text: str, account_name: str) -> str:
    """The CV text that the local model reads for the paragraph and the interests.

    ``account_name`` is the name of the account (``users.name``). It is used here and in the
    check of the answer; it is never sent.
    """
    names = _name_words(account_name)
    # The addresses first: the next steps take a part of an address line away.
    text = without_address_lines(
        without_blocked_lines(cv_text), lambda line: heading_section(line) is not None
    )
    text = remove_contacts(minimize_cv_text(text)).replace(REMOVED, REDACTED)
    kept: list[str] = []
    for line in text.splitlines():
        folded = _fold(line)
        references = _REFERENCES.match(folded)
        if references and not (references.group(1) or "").strip():
            break  # the references are other persons: nothing after this heading is read
        if references or _PRIVATE_LINE.match(folded):  # a reference on one line
            continue
        line = _without_links(line)
        line = _GRADE.sub(REDACTED, line)
        line = _UNIVERSITY.sub(REDACTED, line)
        line = _TITLED_PERSON.sub(REDACTED, line)
        cleaned = _without_name(line, names)
        if cleaned is None:
            continue
        cleaned = _without_marker(_LONG_NUMBER.sub(REDACTED, cleaned).rstrip())
        if cleaned.strip(_SEPARATORS):
            kept.append(cleaned)
    text = "\n".join(kept)
    if len(text) > MAX_MATCHING_CHARS:
        text = text[:MAX_MATCHING_CHARS]
        text = text[: text.rfind("\n")] if "\n" in text else text
    return text


def _has_personal_data(text: str, names: tuple[str, ...]) -> bool:
    return (
        has_address(text)
        or remove_contacts(text) != text
        or minimize_cv_text(text) != text.strip()
        or any(_is_link(match) for match in _LINK.finditer(text))
        or REDACTED.casefold() in text.casefold()
        or REMOVED in text.casefold()
        or bool(_name_spans(text, names))
        or _PERSON_TITLE.search(text) is not None
        or _UNIVERSITY.search(text) is not None
    )


def is_safe_paragraph(text: str) -> bool:
    """The check of a stored paragraph when it is read. An older version of the checks can
    have stored it. The name of the account is not known here."""
    return not _has_personal_data(text, ()) and not has_instruction(text)


def _whole_sentences(text: str, limit: int) -> str:
    kept = ""
    for sentence in _SENTENCE_END.split(text):
        longer = f"{kept} {sentence}".strip()
        if len(longer) > limit:
            break
        kept = longer
    return kept


def _highlights(text: str, source: str, names: tuple[str, ...]) -> str | None:
    """The sentences of the paragraph that pass every check, or None when too little stays."""
    sentences = _SENTENCE_END.split(" ".join(text.split()))
    kept = " ".join(s for s in sentences if _sentence_passes(s, source, names))
    kept = _whole_sentences(kept, MAX_HIGHLIGHT_CHARS)
    if len(_content_words(kept)) < MIN_HIGHLIGHT_WORDS:
        return None
    # Once more for the whole text: a name or an instruction can go over two sentences.
    if _has_personal_data(kept, names) or has_instruction(kept):
        return None
    return kept


def _sentence_passes(text: str, source: str, names: tuple[str, ...]) -> bool:
    if _has_personal_data(text, names) or has_instruction(text):
        return False
    if not set(_NUMBER.findall(text)) <= set(_NUMBER.findall(source)):
        return False
    source_words = set(_PLAIN_WORD.findall(_fold(source)))
    if any(_fold(judgement) not in source_words for judgement in _JUDGEMENT.findall(text)):
        return False
    words = _content_words(text)
    return bool(words) and (len(_not_in_source(words, source)) / len(words) <= MAX_UNGROUNDED_SHARE)


def _content_words(text: str) -> set[str]:
    """The words that the word check compares: folded, no stop word, no number.

    A suffix after an apostrophe ("Teknofest'te") is not a word.
    """
    words = _CHECK_WORD.findall(fold(_SUFFIX.sub("", text)))
    return {word for word in words if word not in STOPWORDS and not word.isdigit()}


def _same_root(word: str, other: str) -> bool:
    """The two words start with the same letters: at least 3, and half of the shorter word.

    This takes another form of a word of the CV as a word of the CV ("çizmiş" for "çizdim",
    "building" for "built"). A rule on the first 5 letters dropped correct Turkish paragraphs.
    """
    shorter = min(len(word), len(other))
    need = max(3, (shorter + 1) // 2)
    return shorter >= need and word[:need] == other[:need]


def _not_in_source(words: set[str], source: str) -> list[str]:
    """The words that are no word of the source, in the same or in another form."""
    known = _content_words(source)
    by_start: dict[str, list[str]] = {}
    for word in known:
        by_start.setdefault(word[:3], []).append(word)
    return sorted(
        word
        for word in words
        if word not in known
        and not any(_same_root(word, other) for other in by_start.get(word[:3], []))
    )


def _quote_lines(source: str) -> tuple[list[str], list[int], list[bool]]:
    """The words of the source in order, the line of each word, and the doubt of each line."""
    words: list[str] = []
    line_of: list[int] = []
    doubt: list[bool] = []
    for number, line in enumerate(source.splitlines()):
        doubt.append(has_doubt(line))
        for word in _PLAIN_WORD.findall(_fold(line)):
            words.append(word)
            line_of.append(number)
    return words, line_of, doubt


def _quoted(quote: str, source: tuple[list[str], list[int], list[bool]]) -> bool:
    """The quote is in the CV word for word, and no line that it is on has a doubt."""
    wanted = _PLAIN_WORD.findall(_fold(quote))
    if not wanted:
        return False
    words, line_of, doubt = source
    size = len(wanted)
    for start in range(len(words) - size + 1):
        if words[start : start + size] == wanted and not any(
            doubt[line] for line in set(line_of[start : start + size])
        ):
            return True
    return False


def with_matching(
    summary: CvSummary, answer: MatchingAnswer, source: str, account_name: str
) -> CvSummary:
    """The summary with what passes of the answer. ``source`` is the text the model read."""
    names = _name_words(account_name)
    lines = _quote_lines(source)
    inferred: list[str] = []
    for item in answer.interests:
        if len(inferred) == MAX_INFERRED_INTERESTS:
            break
        term = find("interest", item.name)
        if term is None or term.name in summary.interests or term.name in inferred:
            continue
        if _quoted(item.evidence, lines):
            inferred.append(term.name)
    return CvSummary(
        skills=summary.skills,
        interests=summary.interests,
        highlights=_highlights(answer.highlights, source, names),
        inferred_interests=inferred,
    )
