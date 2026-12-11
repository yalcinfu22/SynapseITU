"""FR-14 aggregate reads over the reviewed credits schema.

The module never reconstructs provider usage from reservation or ledger rows.
"""

import logging
from datetime import date

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import AsyncSession
from app.errors import ApiError

logger = logging.getLogger(__name__)

# Only known feature names leave the database. The response shape is independent
# of the number of accounts, reservations and ledger entries.
_RESERVATIONS = text("""
WITH scoped AS (
    SELECT CASE WHEN feature IN (
        'ai_search','cv_adaptor','cv_summary','discovery','candidate_ranking','chatbot'
    ) THEN feature ELSE 'other' END AS feature, state
    FROM ai_allowance_reservations WHERE month_start=:month
)
SELECT feature, count(*) FILTER (WHERE state='reserved') AS reserved,
    count(*) FILTER (WHERE state='settled') AS settled,
    count(*) FILTER (WHERE state='released') AS released
FROM scoped GROUP BY feature ORDER BY feature
""")
_TOTALS = text("""
SELECT COALESCE(sum(used_count),0) AS used, COALESCE(sum(reserved_count),0) AS reserved
FROM ai_monthly_usage WHERE month_start=:month
""")
_CV = text("""
SELECT count(*) FILTER (WHERE state='reserved') AS reserved,
       count(*) FILTER (WHERE state='succeeded') AS succeeded,
       count(*) FILTER (WHERE state='failed') AS failed
FROM credit_cv_runs
""")
_SPEND = text("""
SELECT COALESCE(sum(e.amount),0)
FROM credit_transactions AS t JOIN credit_entries AS e USING (event_key)
WHERE t.kind='cv_charge' AND e.account_key='treasury' AND e.amount>0
  AND t.occurred_at >= (CAST(CAST(:month AS date) AS timestamp) AT TIME ZONE 'UTC')
  AND t.occurred_at < ((CAST(CAST(:month AS date) AS timestamp) + interval '1 month') AT TIME ZONE 'UTC')
""")


class ReservationCounts(BaseModel):
    feature: str
    reserved: int
    settled: int
    released: int


class MonthlyAllowance(BaseModel):
    used: int
    reserved: int


class CvRunCounts(BaseModel):
    reserved: int
    succeeded: int
    failed: int


class UsageReport(BaseModel):
    month: date
    reservations: list[ReservationCounts] | None = None
    allowance: MonthlyAllowance | None = None
    cv_runs_all_time: CvRunCounts | None = None
    cv_credits_charged: int | None = None
    provider_tokens: None = None


async def report_usage(db: AsyncSession, month: date) -> UsageReport:
    args = {"month": month}
    try:
        async with db.begin():
            await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            await db.execute(text("SET LOCAL statement_timeout = '2500ms'"))
            allowance = (await db.execute(_TOTALS, args)).mappings().one()
            reservations = (await db.execute(_RESERVATIONS, args)).mappings().all()
            cv = (await db.execute(_CV)).mappings().one()
            charged = await db.scalar(_SPEND, args)
            return UsageReport(
                month=month,
                reservations=[ReservationCounts(**row) for row in reservations],
                allowance=MonthlyAllowance(**allowance),
                cv_runs_all_time=CvRunCounts(**cv),
                cv_credits_charged=int(charged),
            )
    except (OSError, SQLAlchemyError):
        logger.warning("Could not read aggregate AI usage")
    raise ApiError(503, "ai_usage_unavailable", "AI usage is temporarily unavailable.")
