"""Response bodies of the eligibility search (WBS-7.1, D-EP-1, D-EP-2; ADR-0004)."""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.eligibility.models import Opportunity, Requirement
from app.eligibility.rules import Evaluation, RuleResult
from app.eligibility.service import HiddenItem


class OpportunityBrief(BaseModel):
    id: str
    title: str
    description: str
    institution: str | None
    deadline: date | None = Field(
        description="The calendar day of the deadline in UTC. For the text of a page, use "
        "`closes_at`: in another time zone the day can be a different one."
    )
    closes_at: datetime | None = Field(
        default=None,
        description="The instant of the deadline, with a time zone. `null` when the source "
        "has only a day.",
    )
    work_time: str | None = None
    location_type: str | None = None
    city: str | None = None
    tags: list[str] = []
    institution_kind: str | None = None

    @classmethod
    def of(cls, o: Opportunity) -> "OpportunityBrief":
        return cls(
            id=o.id,
            title=o.title,
            description=o.description,
            institution=o.institution,
            deadline=o.deadline,
            closes_at=o.closes_at,
            work_time=o.work_time,
            location_type=o.location_type,
            city=o.city,
            tags=o.tags,
            institution_kind=o.institution_kind,
        )


class RequirementResult(BaseModel):
    """One requirement and its result. The page builds the text from these fields."""

    requirement_id: str
    rule_type: str
    threshold: dict[str, Any]
    status: str
    reason: str | None

    @classmethod
    def of(cls, result: RuleResult, requirement: Requirement) -> "RequirementResult":
        return cls(
            requirement_id=result.requirement_id,
            rule_type=requirement.rule_type,
            threshold=requirement.threshold,
            status=result.status,
            reason=result.reason,
        )


class SearchItemOut(BaseModel):
    opportunity: OpportunityBrief
    verdict: str
    blockers: list[str]
    unmet: list[RequirementResult]  # must-have requirements only
    cannot_check: list[RequirementResult]
    hidden: bool = Field(
        default=False,
        description='The student marked this opportunity as "not interested" (issue #139).',
    )

    @classmethod
    def of(cls, e: Evaluation, hidden: bool = False) -> "SearchItemOut":
        requirements = {r.id: r for r in e.opportunity.requirements}
        return cls(
            opportunity=OpportunityBrief.of(e.opportunity),
            verdict=e.verdict,
            blockers=e.blockers,
            unmet=[RequirementResult.of(r, requirements[r.requirement_id]) for r in e.unmet],
            cannot_check=[
                RequirementResult.of(r, requirements[r.requirement_id]) for r in e.cannot_check
            ],
            hidden=hidden,
        )


class SearchOut(BaseModel):
    items: list[SearchItemOut]
    hint: str | None  # "relax_filters" when there is no result (FR-35)
    work_time_preference: str | None = Field(
        default=None,
        description="The working time of the student's profile preferences, so that the page "
        "can mark the results that fit it. It filters nothing.",
    )


class HiddenItemOut(BaseModel):
    opportunity: OpportunityBrief
    hidden_at: datetime = Field(description="The time of the mark.")

    @classmethod
    def of(cls, item: HiddenItem) -> "HiddenItemOut":
        return cls(opportunity=OpportunityBrief.of(item.opportunity), hidden_at=item.hidden_at)


class HiddenListOut(BaseModel):
    items: list[HiddenItemOut] = Field(description="The marked opportunities, newest first.")
