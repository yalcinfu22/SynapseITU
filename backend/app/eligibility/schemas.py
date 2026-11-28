"""Response bodies of the eligibility search (WBS-7.1, D-EP-1, D-EP-2; ADR-0004)."""

from datetime import date
from typing import Any

from pydantic import BaseModel

from app.eligibility.models import Opportunity, Requirement
from app.eligibility.rules import Evaluation, RuleResult


class OpportunityOut(BaseModel):
    id: str
    title: str
    description: str
    institution: str | None
    deadline: date | None

    @classmethod
    def of(cls, o: Opportunity) -> "OpportunityOut":
        return cls(
            id=o.id,
            title=o.title,
            description=o.description,
            institution=o.institution,
            deadline=o.deadline,
        )


class RequirementOut(BaseModel):
    """One requirement and its result. The page builds the text from these fields."""

    requirement_id: str
    rule_type: str
    threshold: dict[str, Any]
    status: str
    reason: str | None

    @classmethod
    def of(cls, result: RuleResult, requirement: Requirement) -> "RequirementOut":
        return cls(
            requirement_id=result.requirement_id,
            rule_type=requirement.rule_type,
            threshold=requirement.threshold,
            status=result.status,
            reason=result.reason,
        )


class SearchItemOut(BaseModel):
    opportunity: OpportunityOut
    verdict: str
    blockers: list[str]
    unmet: list[RequirementOut]  # must-have requirements only
    cannot_check: list[RequirementOut]

    @classmethod
    def of(cls, e: Evaluation) -> "SearchItemOut":
        requirements = {r.id: r for r in e.opportunity.requirements}
        return cls(
            opportunity=OpportunityOut.of(e.opportunity),
            verdict=e.verdict,
            blockers=e.blockers,
            unmet=[RequirementOut.of(r, requirements[r.requirement_id]) for r in e.unmet],
            cannot_check=[
                RequirementOut.of(r, requirements[r.requirement_id]) for r in e.cannot_check
            ],
        )


class SearchOut(BaseModel):
    items: list[SearchItemOut]
    hint: str | None  # "relax_filters" when there is no result (FR-35)
