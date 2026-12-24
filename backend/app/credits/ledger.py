"""Transactional posting for WBS-11.1 credits."""

from dataclasses import dataclass
from uuid import UUID, uuid4


class CreditError(ValueError):
    """A credit operation violates a business rule."""


class InactiveRewardIdentity(CreditError):
    """A reward participant no longer exists."""


class InsufficientCredits(CreditError):
    pass


@dataclass(frozen=True)
class Transfer:
    event_key: str
    kind: str
    source: str
    target: str
    amount: int

    def __post_init__(self) -> None:
        if self.amount <= 0 or self.source == self.target:
            raise CreditError("A transfer needs a positive amount and two different accounts")


async def user_account(connection, user_id: UUID) -> str:
    await connection.execute(
        "INSERT INTO credit_accounts (key, kind, user_id) VALUES ($1, 'user', $2) "
        "ON CONFLICT (user_id) DO NOTHING",
        f"user:{uuid4()}",
        user_id,
    )
    return await connection.fetchval("SELECT key FROM credit_accounts WHERE user_id = $1", user_id)


async def escrow_account(connection, key: str) -> str:
    await connection.execute(
        "INSERT INTO credit_accounts (key, kind) VALUES ($1, 'escrow') ON CONFLICT (key) DO NOTHING",
        key,
    )
    return key


async def post_transfer(connection, transfer: Transfer) -> bool:
    """Post inside the caller's transaction. Reusing a key cannot change the transfer."""
    entries = {transfer.source: -transfer.amount, transfer.target: transfer.amount}
    accounts = await connection.fetch(
        "SELECT key, kind, user_id, balance FROM credit_accounts WHERE key = ANY($1::text[]) "
        "ORDER BY key FOR UPDATE",
        list(entries),
    )
    if len(accounts) != 2:
        raise CreditError("Credit account not found")
    detached = any(account["kind"] == "user" and account["user_id"] is None for account in accounts)
    created = await connection.fetchval(
        "INSERT INTO credit_transactions (event_key, kind) SELECT $1, $2 WHERE NOT $3 "
        "ON CONFLICT DO NOTHING RETURNING event_key",
        transfer.event_key,
        transfer.kind,
        detached,
    )
    if created is None:
        rows = await connection.fetch(
            "SELECT e.account_key, e.amount, t.kind FROM credit_entries AS e "
            "JOIN credit_transactions AS t USING (event_key) WHERE event_key = $1",
            transfer.event_key,
        )
        if not rows and detached:
            raise CreditError("Credit account is no longer active")
        if (
            not rows
            or rows[0]["kind"] != transfer.kind
            or {row["account_key"]: row["amount"] for row in rows} != entries
        ):
            raise CreditError("The credit event key already belongs to another transfer")
        return False

    for account in accounts:
        if account["kind"] != "treasury" and account["balance"] + entries[account["key"]] < 0:
            raise InsufficientCredits("The account has insufficient credits")
    for key, amount in sorted(entries.items()):
        await connection.execute(
            "UPDATE credit_accounts SET balance = balance + $2 WHERE key = $1", key, amount
        )
        await connection.execute(
            "INSERT INTO credit_entries (event_key, account_key, amount) VALUES ($1, $2, $3)",
            transfer.event_key,
            key,
            amount,
        )
    return True
