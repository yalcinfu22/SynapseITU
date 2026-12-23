"""Read-only aggregates over a reporting window supplied by the usage owner."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel

from app.admin.api import active_admin
from app.ai.usage import Usage
from app.errors import ApiError, error_responses


@dataclass(frozen=True)
class UsageSnapshot:
    """Already time-filtered count-only records from the approved telemetry reader."""

    starts_at: datetime
    ends_at: datetime
    records: Sequence[Usage]


UsageReader = Callable[[], Awaitable[UsageSnapshot]]


class UsageTotals(BaseModel):
    calls: int = 0
    failed_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def add(self, usage: Usage) -> None:
        self.calls += 1
        self.failed_calls += int(not usage.ok)
        self.prompt_tokens += usage.prompt_tokens
        self.completion_tokens += usage.completion_tokens


class FeatureUsage(UsageTotals):
    feature: str
    kind: Literal["llm", "embedding"]


class UsageReport(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    totals: UsageTotals
    items: list[FeatureUsage]


def _aggregate(snapshot: UsageSnapshot) -> UsageReport:
    if snapshot.starts_at >= snapshot.ends_at:
        raise ValueError("Invalid usage reporting window.")
    groups: dict[tuple[str, Literal["llm", "embedding"]], FeatureUsage] = {}
    totals = UsageTotals()
    for usage in snapshot.records:
        key = (usage.feature, usage.kind)
        if key not in groups:
            groups[key] = FeatureUsage(feature=usage.feature, kind=usage.kind)
        groups[key].add(usage)
        totals.add(usage)
    return UsageReport(
        starts_at=snapshot.starts_at,
        ends_at=snapshot.ends_at,
        totals=totals,
        items=[groups[key] for key in sorted(groups)],
    )


def create_ai_usage_router(reader: UsageReader | None) -> APIRouter:
    router = APIRouter(
        prefix="/admin",
        tags=["administration"],
        dependencies=[Depends(active_admin)],
        responses=error_responses(401, 403, 503),
    )

    @router.get("/ai-usage")
    async def ai_usage() -> UsageReport:
        if reader is None:
            raise ApiError(503, "ai_usage_not_configured", "AI usage reporting is not configured.")
        try:
            return _aggregate(await reader())
        except Exception:  # noqa: BLE001 - keep reader errors and telemetry out of the response
            pass
        raise ApiError(
            503, "ai_usage_unavailable", "AI usage reporting is temporarily unavailable."
        )

    return router
