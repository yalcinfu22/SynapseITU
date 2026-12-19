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
    summaries: CvSummaries | None  # None selects the configured profile runtime port.
    switch: FeatureSwitch
    ranker: Ranker

    def build(
        self, *, runtime_summaries: CvSummaries | None = None
    ) -> tuple[AISearchService, PostgresAllowance]:
        summaries = self.summaries if self.summaries is not None else runtime_summaries
        if summaries is None:
            raise ValueError("AI search requires a CV summary reader")
        allowance = PostgresAllowance(self.pool, self.settings, self.credit_balance)
        return (
            AISearchService(
                eligibility=self.eligibility,
                summaries=summaries,
                switch=self.switch,
                allowance=allowance,
                ranker=self.ranker,
            ),
            allowance,
        )
