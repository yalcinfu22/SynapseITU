"""'Most fitting for me' (WBS-8.2, UC-07, FR-38, FR-39; decisions D-8.2-00 to D-8.2-13)."""

from dataclasses import dataclass, field
from enum import StrEnum

from app.ai.errors import FeatureSwitchedOff
from app.ai_search.ports import Allowance, CvSummaries, FeatureSwitch
from app.ai_search.ranking import FEATURE, Language, Mode, Ranker
from app.eligibility.models import Opportunity
from app.eligibility.rules import RuleResult
from app.eligibility.service import EligibilityService


class Outcome(StrEnum):
    OK = "ok"
    SWITCH_OFF = "switch_off"
    NO_CV_SUMMARY = "no_cv_summary"
    LIMIT_REACHED = "limit_reached"
    EMPTY_POOL = "empty_pool"


@dataclass(frozen=True)
class Item:
    opportunity: Opportunity
    reason: str | None
    missing_plus: list[RuleResult]  # each with its status: not met or cannot be checked


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    mode: Mode | None = None
    items: list[Item] = field(default_factory=list)
    # With an empty pool: how many eligible opportunities the student hid (issue #139).
    hidden_eligible: int = 0


class AISearchService:
    def __init__(
        self,
        *,
        eligibility: EligibilityService,
        summaries: CvSummaries,
        switch: FeatureSwitch,
        allowance: Allowance,
        ranker: Ranker,
    ) -> None:
        self.eligibility = eligibility
        self.summaries = summaries
        self.switch = switch
        self.allowance = allowance
        self.ranker = ranker

    async def run(self, student_id: str, key: str, *, language: Language = "en") -> Result:
        """``key`` makes the reservation idempotent (one run for one request). The reasons of
        the LLM ranking are in ``language``."""
        if not await self.switch.is_on(FEATURE):
            return Result(Outcome.SWITCH_OFF)
        summary = await self.summaries.text(student_id)
        # The paragraph of the CV is read only when a model on this machine can get it.
        local = (
            await self.summaries.local_text(student_id) if self.ranker.reads_local_text() else None
        )
        if not summary and self.ranker.only_local():
            summary = local  # a CV with a paragraph and no list
        if not summary:
            return Result(Outcome.NO_CV_SUMMARY)

        reservation = await self.allowance.reserve(student_id, FEATURE, key)
        if reservation is None:
            return Result(Outcome.LIMIT_REACHED)

        settled = False
        try:
            pool = await self.eligibility.eligible_pool(student_id)
            if not pool:
                hidden = await self.eligibility.hidden_eligible_count(student_id)
                return Result(Outcome.EMPTY_POOL, hidden_eligible=hidden)

            if not await self.switch.is_on(FEATURE):
                return Result(Outcome.SWITCH_OFF)
            ranking = await self.ranker.rank(
                summary,
                [e.opportunity for e in pool],
                language=language,
                local_summary=local,
            )
            if ranking.mode is Mode.LLM:
                # Only a successful AI ranking counts as a run (data-contract.md, line 86).
                await self.allowance.settle(reservation)
                settled = True

            missing_plus = {e.opportunity.id: e.missing_plus for e in pool}
            items = [
                Item(r.opportunity, r.reason, missing_plus[r.opportunity.id]) for r in ranking.items
            ]
            return Result(Outcome.OK, ranking.mode, items)
        except FeatureSwitchedOff:
            return Result(Outcome.SWITCH_OFF)
        finally:
            if not settled:
                await self.allowance.release(reservation)
