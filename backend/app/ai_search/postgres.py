"""Compose the AI search service with the shared PostgreSQL allowance."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.ai_search.ports import CvSummaries, FeatureSwitch
from app.ai_search.ranking import Ranker
from app.ai_search.service import AISearchService
from app.credits.allowance import AllowancePolicy
from app.credits.postgres_allowance import AllowanceConnection, PostgresAllowance
from app.eligibility.service import EligibilityService


@dataclass(frozen=True)
class PostgresAISearch:
    pool: AllowanceConnection
    settings: Callable[[], Awaitable[AllowancePolicy]]
    credit_balance: Callable[[str], Awaitable[int]]
    eligibility: EligibilityService
    summaries: CvSummaries
    switch: FeatureSwitch
    ranker: Ranker

    def build(self) -> tuple[AISearchService, PostgresAllowance]:
        allowance = PostgresAllowance(self.pool, self.settings, self.credit_balance)
        return (
            AISearchService(
                eligibility=self.eligibility,
                summaries=self.summaries,
                switch=self.switch,
                allowance=allowance,
                ranker=self.ranker,
            ),
            allowance,
        )
