"""The five tools of the university chatbot (WBS-10.3; D-10.3-01 to D-10.3-13, C10-1, C10-3).

The conversation flow (WBS-10.3, Ahmed Said) calls ``await tools.call(name, arguments)``.
Every answer has the frame ``{"found", "results", "sources"}``:

* ``sources`` has the records that the answer used, so each answer can link to them
  (FR-53, NFR-24).
* ``found: false`` means that no record matches. The chat then says "not in our data" (FR-54).
* A wrong call comes back as data with ``error``, so the model can correct it. A store failure
  raises, because it is not "no data" (D-10.3-08).

The tools search by keywords only, with no embedding call, so NFR-17 does not apply to them
(D-10.3-03). They never get the student (NFR-07, D-10.3-02).
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from app.chatbot_tools.ports import Opportunities, UniversityRecord, UniversityRecords
from app.chatbot_tools.schemas import (
    CompareOpportunitiesIn,
    ComparisonAnswer,
    GetOpportunityIn,
    GetUniversityRecordIn,
    LinkOut,
    OpportunitiesAnswer,
    OpportunityAnswer,
    OpportunityDetail,
    OpportunitySummary,
    RecordAnswer,
    RecordDetail,
    RecordsAnswer,
    RecordSummary,
    RequirementOut,
    SearchOpportunitiesIn,
    SearchUniversityRecordsIn,
    Source,
)
from app.eligibility.models import Opportunity
from app.eligibility.rules import accepts_applications, clocks
from app.redaction import remove_contacts
from app.text import best_matches, fold, tokenize

SUMMARY_LENGTH = 300
DETAIL_LENGTH = 1500
INSTITUTIONS_IN_A_HINT = 20
INTERNSHIP = re.compile(r"\b(?:intern(?:ship|ships|s)?|staj\w*)\b")

# The detail fields that may go to the LLM provider, for each kind (NFR-07, C10-3).
# From the 13.1 models in #40; Amr confirms them on #57. All other keys are dropped.
ALLOWED_DETAILS = {
    "program": ("department", "degree_level"),
    "lab": ("research_areas",),
    "position": ("position_type", "status", "application_deadline"),
}

# The threshold keys of each rule type (data contract of WBS-14.7). All other keys are dropped.
ALLOWED_THRESHOLD = {
    "degree_level": ("min",),
    "field_of_study": ("fields",),
    "skill": ("skill",),
    "language": ("code", "min"),
    "grade": ("min", "scale"),
}

_KEYWORDS = "Send keywords in Turkish and in English."
_NOT_FOUND = 'found=false: no record matches. Answer "not in our data".'


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


@dataclass(frozen=True)
class _Tool:
    description: str
    input: type[BaseModel]
    output: type[BaseModel]
    run: Callable[[Any], Awaitable[BaseModel]]


class _UnknownInstitution(Exception):
    def __init__(self, known: list[str]) -> None:
        self.known = known


class ChatbotTools:
    def __init__(
        self,
        opportunities: Opportunities,
        records: UniversityRecords,
        today: Callable[[], date] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._opportunities = opportunities
        self._records = records
        self._now, self._today = clocks(today, now)
        self._tools = {
            "search_opportunities": _Tool(
                "Search the open opportunities by keywords, institution and deadline. "
                f"With no query, nearest deadline first. total_matches is before the limit. "
                f"Imported university positions are in search_university_records. {_KEYWORDS} {_NOT_FOUND}",
                SearchOpportunitiesIn,
                OpportunitiesAnswer,
                self._search_opportunities,
            ),
            "get_opportunity": _Tool(
                f"One open opportunity with its description and requirements. {_NOT_FOUND}",
                GetOpportunityIn,
                OpportunityAnswer,
                self._get_opportunity,
            ),
            "compare_opportunities": _Tool(
                "2 to 5 open opportunities with the same fields, in the order of the ids. "
                f"not_found lists the ids with no open opportunity. {_NOT_FOUND}",
                CompareOpportunitiesIn,
                ComparisonAnswer,
                self._compare_opportunities,
            ),
            "search_university_records": _Tool(
                "Search imported university programs, labs and positions, including internships, by keywords. "
                f"{_KEYWORDS} {_NOT_FOUND}",
                SearchUniversityRecordsIn,
                RecordsAnswer,
                self._search_university_records,
            ),
            "get_university_record": _Tool(
                "One program, lab or position with its details. A position has links to "
                f"its lab and its program. {_NOT_FOUND}",
                GetUniversityRecordIn,
                RecordAnswer,
                self._get_university_record,
            ),
        }
        self.definitions = [
            ToolDefinition(
                name,
                tool.description,
                tool.input.model_json_schema(),
                tool.output.model_json_schema(),
            )
            for name, tool in self._tools.items()
        ]

    async def call(self, name: str, arguments: Any) -> dict[str, Any]:
        tool = self._tools.get(name)
        if tool is None:
            return _error("unknown_tool", f"No tool {name!r}. Tools: {', '.join(self._tools)}.")
        try:
            params = tool.input.model_validate(arguments)
        except ValidationError as err:
            return _error("invalid_arguments", _describe(err))
        try:
            answer = await tool.run(params)
        except _UnknownInstitution as err:
            names = "; ".join(err.known[:INSTITUTIONS_IN_A_HINT])
            return _error("unknown_institution", f"No institution matches. Institutions: {names}.")
        return answer.model_dump(mode="json")

    # --- Opportunities -----------------------------------------------------------------------

    async def _open(self) -> list[Opportunity]:
        today, now = self._today(), self._now and self._now()
        return [
            o
            for o in await self._opportunities.open_opportunities()
            if accepts_applications(o, today, now)
        ]

    async def _opportunity(self, opportunity_id: str) -> Opportunity | None:
        found = await self._opportunities.opportunity(opportunity_id)
        now = self._now and self._now()
        return found if found and accepts_applications(found, self._today(), now) else None

    async def _search_opportunities(self, p: SearchOpportunitiesIn) -> OpportunitiesAnswer:
        items = await self._open()
        if p.institution:
            items = _of_institution(items, p.institution)
        if p.deadline_from:
            items = [o for o in items if o.deadline is None or o.deadline >= p.deadline_from]
        if tokenize(p.query):
            items = best_matches(p.query, items, Opportunity.search_text)
        else:
            items = sorted(items, key=lambda o: (o.deadline is None, o.deadline or date.max))
        total_matches = len(items)
        items = items[: p.limit]
        return OpportunitiesAnswer(
            total_matches=total_matches,
            found=bool(items),
            results=[
                OpportunitySummary(
                    id=o.id,
                    title=_text(o.title),
                    institution=_text(o.institution),
                    deadline=o.deadline,
                    summary=_text(o.description, SUMMARY_LENGTH),
                )
                for o in items
            ],
            sources=[_opportunity_source(o) for o in items],
        )

    async def _get_opportunity(self, p: GetOpportunityIn) -> OpportunityAnswer:
        found = await self._opportunity(p.id)
        items = [found] if found else []
        return OpportunityAnswer(
            found=bool(items),
            results=[_opportunity_detail(o) for o in items],
            sources=[_opportunity_source(o) for o in items],
        )

    async def _compare_opportunities(self, p: CompareOpportunitiesIn) -> ComparisonAnswer:
        items, not_found = [], []
        for opportunity_id in p.ids:
            found = await self._opportunity(opportunity_id)
            if found:
                items.append(found)
            else:
                not_found.append(opportunity_id)
        return ComparisonAnswer(
            found=bool(items),
            results=[_opportunity_detail(o) for o in items],
            sources=[_opportunity_source(o) for o in items],
            not_found=not_found,
        )

    async def named_internships(self, question: str) -> dict[str, Any] | None:
        """Internal restricted lookup for internship questions naming one exact institution.

        Read both stores. Keep only internship records from that institution, never substitute
        a different university. Return None for questions this narrow route cannot identify.
        """
        normalized = " ".join(re.findall(r"[a-z0-9]+", fold(question)))
        if not INTERNSHIP.search(normalized):
            return None
        opportunities = await self._open()
        records = await self._records.active("position")
        names = {item.institution for item in [*opportunities, *records] if item.institution}
        matches = {
            name
            for name in names
            if re.search(
                r"(?<!\w)" + re.escape(" ".join(re.findall(r"[a-z0-9]+", fold(name)))) + r"(?!\w)",
                normalized,
            )
        }
        if len(matches) != 1:
            return None
        institution = matches.pop()
        # Only a simple deadline question permits a deterministic answer; a more
        # specific role/field question still goes to the model with scoped evidence.
        institution_words = " ".join(re.findall(r"[a-z0-9]+", fold(institution)))
        remainder = re.sub(r"(?<!\w)" + re.escape(institution_words) + r"(?!\w)", "", normalized)
        generic = {
            "what",
            "is",
            "the",
            "a",
            "an",
            "of",
            "for",
            "at",
            "in",
            "on",
            "does",
            "when",
            "do",
            "close",
            "closes",
            "application",
            "deadline",
            "date",
            "internship",
            "intern",
            "internships",
            "staj",
            "stajin",
            "stajyer",
            "icin",
            "son",
            "basvuru",
            "tarihi",
            "nedir",
            "ne",
            "zaman",
        }
        simple_deadline = not (set(remainder.split()) - generic)
        selected_opportunities = [
            item
            for item in opportunities
            if item.institution == institution and INTERNSHIP.search(fold(item.title))
        ]
        selected_records = [
            item
            for item in records
            if item.institution == institution
            and INTERNSHIP.search(fold(f"{item.name} {item.details.get('position_type', '')}"))
        ]
        results: list[dict[str, Any]] = []
        sources: list[Source] = []
        for item in selected_opportunities[:5]:
            results.append(
                {
                    **_opportunity_detail(item).model_dump(mode="json"),
                    "description": _text(item.description, SUMMARY_LENGTH),
                    "kind": "opportunity",
                }
            )
            sources.append(_opportunity_source(item))
        for item in selected_records[:5]:
            results.append(
                {
                    "id": item.id,
                    "kind": item.kind,
                    "name": _text(item.name),
                    "institution": _text(item.institution),
                    "description": _text(item.description, SUMMARY_LENGTH),
                    "details": _allowed(item.details, ALLOWED_DETAILS[item.kind]),
                }
            )
            sources.append(_record_source(item))
        return {
            "found": bool(results),
            "results": results,
            "sources": [source.model_dump(mode="json") for source in sources],
            "total_matches": len(selected_opportunities) + len(selected_records),
            "simple_deadline": simple_deadline,
        }

    # --- University records ------------------------------------------------------------------

    async def _search_university_records(self, p: SearchUniversityRecordsIn) -> RecordsAnswer:
        items = await self._records.active(p.kind)
        if p.institution:
            items = _of_institution(items, p.institution)
        items = best_matches(p.query, items, lambda r: f"{r.name} {r.description}")[: p.limit]
        return RecordsAnswer(
            found=bool(items),
            results=[
                RecordSummary(
                    id=r.id,
                    kind=r.kind,
                    name=_text(r.name),
                    institution=_text(r.institution),
                    summary=_text(r.description, SUMMARY_LENGTH),
                    source_url=_link(r.source_url),
                )
                for r in items
            ],
            sources=[_record_source(r) for r in items],
        )

    async def _get_university_record(self, p: GetUniversityRecordIn) -> RecordAnswer:
        record = await self._records.get(p.id)
        if record is None:
            return RecordAnswer(found=False, results=[], sources=[])
        links = await self._records.links(record.id)
        detail = RecordDetail(
            id=record.id,
            kind=record.kind,
            name=_text(record.name),
            institution=_text(record.institution),
            description=_text(record.description, DETAIL_LENGTH),
            source_url=_link(record.source_url),
            details=_allowed(record.details, ALLOWED_DETAILS[record.kind]),
            links=[
                LinkOut(
                    relation=link.relation,
                    id=link.record.id,
                    kind=link.record.kind,
                    name=_text(link.record.name),
                )
                for link in links
            ],
        )
        # The linked records are sources too, so the answer can link to them (NFR-24).
        sources = [_record_source(record)] + [_record_source(link.record) for link in links]
        return RecordAnswer(found=True, results=[detail], sources=sources)


def _text[T: (str, None)](value: T, limit: int | None = None) -> T:
    """A free text of a record, without contact data (NFR-07). The cut comes last."""
    return value if value is None else remove_contacts(value)[:limit]


def _value(value: Any) -> Any:
    if isinstance(value, str):
        return _text(value)
    if isinstance(value, list):
        return [_value(v) for v in value]
    return value if isinstance(value, int | float | bool) else None


def _allowed(data: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: _value(data[k]) for k in keys if k in data}


def _link(url: str) -> str | None:
    """A link is an http(s) address with no user name in it."""
    parts = urlsplit(url)
    return url if parts.scheme in ("http", "https") and "@" not in parts.netloc else None


def _initials(text: str) -> str:
    return "".join(term[0] for term in tokenize(text))


def _compact(text: str) -> str:
    return "".join(c for c in fold(text) if c.isalnum())


def _same_institution(name: str | None, wanted: str) -> bool:
    """The value comes from an LLM, which does not know our exact names.

    A match: all words of the value are in the name, or one is the initials of the other.
    """
    if name is None:
        return False
    words = set(tokenize(wanted))
    if words and words <= set(tokenize(name)):
        return True
    return _compact(wanted) in (_compact(name), _initials(name)) or _initials(wanted) == _compact(
        name
    )


def _of_institution[T: (Opportunity, UniversityRecord)](items: list[T], wanted: str) -> list[T]:
    matching = [item for item in items if _same_institution(item.institution, wanted)]
    known = sorted({item.institution for item in items if item.institution})
    if not matching and known:
        raise _UnknownInstitution([_text(name) for name in known])
    return matching


def _opportunity_source(o: Opportunity) -> Source:
    return Source(type="opportunity", id=o.id, title=_text(o.title), source_url=None)


def _record_source(r: UniversityRecord) -> Source:
    return Source(type=r.kind, id=r.id, title=_text(r.name), source_url=_link(r.source_url))


def _opportunity_detail(o: Opportunity) -> OpportunityDetail:
    return OpportunityDetail(
        id=o.id,
        title=_text(o.title),
        institution=_text(o.institution),
        deadline=o.deadline,
        description=_text(o.description, DETAIL_LENGTH),
        requirements=[
            RequirementOut(
                rule_type=r.rule_type,
                threshold=_allowed(r.threshold, ALLOWED_THRESHOLD[r.rule_type]),
                must_have=r.must_have,
            )
            for r in o.requirements
        ],
    )


def _error(code: str, message: str) -> dict[str, Any]:
    return {
        "found": False,
        "results": [],
        "sources": [],
        "error": {"code": code, "message": message},
    }


def _describe(err: ValidationError) -> str:
    """Field names and reasons only; the input values are not repeated."""
    return "; ".join(
        f"{'.'.join(str(part) for part in e['loc']) or 'arguments'}: {e['msg']}"
        for e in err.errors()
    )
