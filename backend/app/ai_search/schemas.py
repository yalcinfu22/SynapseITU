"""Request and response bodies of the AI search (WBS-8.2, D-EP-4; ADR-0004)."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.ai_search.service import Item, Result
from app.eligibility.schemas import OpportunityBrief, RequirementResult


class RunIn(BaseModel):
    # The language of the page (NFR-16: Turkish and English). The reasons are in it.
    language: Literal["tr", "en"] = "en"
    key: UUID  # one key for one run: the reservation is unique on (user, feature, key)


class ItemOut(BaseModel):
    opportunity: OpportunityBrief
    reason: str | None  # None in a fallback: the page shows the note of the mode
    missing_plus: list[RequirementResult]  # plus requirements only, with their status

    @classmethod
    def of(cls, item: Item) -> "ItemOut":
        requirements = {r.id: r for r in item.opportunity.requirements}
        return cls(
            opportunity=OpportunityBrief.of(item.opportunity),
            reason=item.reason,
            missing_plus=[
                RequirementResult.of(r, requirements[r.requirement_id]) for r in item.missing_plus
            ],
        )


class RunOut(BaseModel):
    outcome: str
    mode: str | None
    items: list[ItemOut]
    hidden_eligible: int = Field(
        description=(
            "The number of eligible opportunities that the student has hidden. More than 0 "
            'only with the outcome "empty_pool": all eligible opportunities are hidden.'
        )
    )

    @classmethod
    def of(cls, result: Result) -> "RunOut":
        return cls(
            outcome=result.outcome,
            mode=result.mode,
            items=[ItemOut.of(i) for i in result.items],
            hidden_eligible=result.hidden_eligible,
        )
