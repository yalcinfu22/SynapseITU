"""Prepare settled credits for erasure in the account deletion transaction."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError

_UNSETTLED = text("""
    SELECT EXISTS (
        SELECT 1 FROM ai_monthly_usage
        WHERE user_id=:uid AND reserved_count <> 0
    ) OR EXISTS (
        SELECT 1 FROM ai_allowance_reservations
        WHERE user_id=:uid AND state='reserved'
    ) OR EXISTS (
        SELECT 1 FROM credit_cv_runs AS run
        LEFT JOIN credit_accounts AS escrow ON escrow.key=run.escrow_key
        WHERE run.user_id=:uid AND (run.state='reserved' OR escrow.balance <> 0)
    ) OR EXISTS (
        SELECT 1 FROM credit_question_boosts AS boost
        JOIN credit_accounts AS escrow ON escrow.key=boost.escrow_key
        WHERE boost.asker_id=:uid AND (NOT boost.closed OR escrow.balance <> 0)
    ) OR EXISTS (
        SELECT 1 FROM credit_notification_outbox
        WHERE recipient_id=:uid AND delivered_at IS NULL
    )
""")

# Profile rewards encode the beneficiary UUID. Upvote rewards encode the voter UUID,
# potentially on a different account. Skip erasure if any retained key names this user.
_IDENTIFYING_HISTORY = text("""
    SELECT EXISTS (
        SELECT 1 FROM credit_transactions WHERE strpos(lower(event_key), :identifier) > 0
    ) OR EXISTS (
        SELECT 1 FROM credit_reward_events WHERE strpos(lower(event_key), :identifier) > 0
    )
""")


def _blocked() -> ApiError:
    return ApiError(409, "deletion_blocked", "Account deletion needs further review.")


def _opaque_account(key: str, user_id: UUID) -> bool:
    prefix, _, identifier = key.partition(":")
    if prefix != "user":
        return False
    try:
        account_id = UUID(identifier)
    except ValueError:
        return False
    return account_id != user_id


async def prepare_credit_erasure(db: AsyncSession, user_id: UUID) -> None:
    """Detach the user from settled credit history without rewriting ledger entries.

    Call after the deletion service acquires the user lock. Credit writers must also
    fence stale account keys before this adapter can be mounted.
    """
    if not db.in_transaction():
        raise RuntimeError("Credit erasure requires the deletion transaction.")

    params = {"uid": user_id}
    if not await db.scalar(text("SELECT true FROM users WHERE id=:uid FOR UPDATE"), params):
        raise _blocked()

    # Credit transfers lock account rows. If one is active, fail the deletion
    # transaction rather than waiting while holding the user lock it may need.
    account = (
        await db.execute(
            text("SELECT key, balance FROM credit_accounts WHERE user_id=:uid FOR UPDATE NOWAIT"),
            params,
        )
    ).one_or_none()
    if account is not None and (account.balance != 0 or not _opaque_account(account.key, user_id)):
        raise _blocked()

    if await db.scalar(_UNSETTLED, params) or await db.scalar(
        _IDENTIFYING_HISTORY, {"identifier": str(user_id)}
    ):
        raise _blocked()

    # Settled operational rows retain direct, restrictive user FKs. The historical
    # account, entries and zeroed escrows stay intact. Allowance data cascades with users.
    await db.execute(
        text(
            "DELETE FROM credit_notification_outbox WHERE recipient_id=:uid AND delivered_at IS NOT NULL"
        ),
        params,
    )
    await db.execute(
        text("DELETE FROM credit_cv_runs WHERE user_id=:uid AND state<>'reserved'"), params
    )
    await db.execute(
        text("DELETE FROM credit_question_boosts WHERE asker_id=:uid AND closed"), params
    )
    if account is not None:
        await db.execute(text("UPDATE credit_accounts SET user_id=NULL WHERE user_id=:uid"), params)
