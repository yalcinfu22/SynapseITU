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

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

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
from app.eligibility.rules import accepts_applications
from app.text import best_matches, fold, tokenize

SUMMARY_LENGTH = 300

# The detail fields that may go to the LLM provider, for each kind (NFR-07, C10-3).
# From the 13.1 models in #40; Amr confirms them on #57. All other keys are dropped.
ALLOWED_DETAILS = {
    "program": ("department", "degree_level"),
    "lab": ("research_areas",),
    "position": ("position_type", "status", "application_deadline"),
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


class ChatbotTools:
    def __init__(
        self,
        opportunities: Opportunities,
        records: UniversityRecords,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._opportunities = opportunities
        self._records = records
        self._today = today
        self._tools = {
            "search_opportunities": _Tool(
                "Search the open opportunities by keywords, institution and deadline. "
                f"With no query, nearest deadline first. {_KEYWORDS} {_NOT_FOUND}",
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
                "Search the university programs, labs and positions by keywords. "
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
        answer = await tool.run(params)
        return answer.model_dump(mode="json")

    # --- Opportunities -----------------------------------------------------------------------

    async def _open(self) -> list[Opportunity]:
        today = self._today()
        return [
            o
            for o in await self._opportunities.open_opportunities()
            if accepts_applications(o, today)
        ]

    async def _opportunity(self, opportunity_id: str) -> Opportunity | None:
        found = await self._opportunities.opportunity(opportunity_id)
        return found if found and accepts_applications(found, self._today()) else None

    async def _search_opportunities(self, p: SearchOpportunitiesIn) -> OpportunitiesAnswer:
        items = await self._open()
        if p.institution:
            items = [o for o in items if _same_institution(o.institution, p.institution)]
        if p.deadline_from:
            items = [o for o in items if o.deadline is None or o.deadline >= p.deadline_from]
        if tokenize(p.query):
            items = best_matches(p.query, items, Opportunity.search_text)
        else:
            items = sorted(items, key=lambda o: (o.deadline is None, o.deadline or date.max))
        items = items[: p.limit]
        return OpportunitiesAnswer(
            found=bool(items),
            results=[
                OpportunitySummary(
                    id=o.id,
                    title=o.title,
                    institution=o.institution,
                    deadline=o.deadline,
                    summary=o.description[:SUMMARY_LENGTH],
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

    # --- University records ------------------------------------------------------------------

    async def _search_university_records(self, p: SearchUniversityRecordsIn) -> RecordsAnswer:
        items = await self._records.active(p.kind)
        if p.institution:
            items = [r for r in items if _same_institution(r.institution, p.institution)]
        items = best_matches(p.query, items, lambda r: f"{r.name} {r.description}")[: p.limit]
        return RecordsAnswer(
            found=bool(items),
            results=[
                RecordSummary(
                    id=r.id,
                    kind=r.kind,
                    name=r.name,
                    institution=r.institution,
                    summary=r.description[:SUMMARY_LENGTH],
                    source_url=r.source_url,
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
            name=record.name,
            institution=record.institution,
            description=record.description,
            source_url=record.source_url,
            details={
                k: record.details[k] for k in ALLOWED_DETAILS[record.kind] if k in record.details
            },
            links=[
                LinkOut(
                    relation=link.relation,
                    id=link.record.id,
                    kind=link.record.kind,
                    name=link.record.name,
                )
                for link in links
            ],
        )
        # The linked records are sources too, so the answer can link to them (NFR-24).
        sources = [_record_source(record)] + [_record_source(link.record) for link in links]
        return RecordAnswer(found=True, results=[detail], sources=sources)


def _same_institution(value: str | None, wanted: str) -> bool:
    """The value comes from an LLM, so the letter case must not matter."""
    return value is not None and fold(value).strip() == fold(wanted).strip()


def _opportunity_source(o: Opportunity) -> Source:
    return Source(type="opportunity", id=o.id, title=o.title, source_url=None)


def _record_source(r: UniversityRecord) -> Source:
    return Source(type=r.kind, id=r.id, title=r.name, source_url=r.source_url)


def _opportunity_detail(o: Opportunity) -> OpportunityDetail:
    return OpportunityDetail(
        id=o.id,
        title=o.title,
        institution=o.institution,
        deadline=o.deadline,
        description=o.description,
        requirements=[
            RequirementOut(rule_type=r.rule_type, threshold=r.threshold, must_have=r.must_have)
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
