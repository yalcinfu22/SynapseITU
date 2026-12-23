"""Durable recovery metadata for reserved CV Adaptor runs."""

from dataclasses import dataclass
from uuid import UUID

from asyncpg import Connection

from app.cv_adaptor.execution import RequestIdentity, RunClaim


@dataclass(frozen=True)
class ClaimSnapshot:
    claim: RunClaim
    dispatched: bool
    expired: bool


def require_transaction(connection: Connection) -> None:
    if not connection.is_in_transaction():
        raise RuntimeError("CV run claim writes require a transaction.")


async def save_claim(
    connection: Connection,
    claim: RunClaim,
) -> bool:
    """Save a claim in the transaction that reserves its credits."""

    require_transaction(connection)

    saved = await connection.fetchval(
        """
        INSERT INTO cv_adaptor_claims (
            run_id, student_id, cv_document_id,
            opportunity_id, consent_version, requirements_digest
        )
        SELECT r.id, r.user_id, d.id, o.id, d.consent_version, $6
        FROM credit_cv_runs AS r
        JOIN users AS u ON u.id = r.user_id
        JOIN cv_documents AS d ON d.user_id = u.id
        JOIN opportunities AS o ON o.id = $4
        WHERE r.id = $1
          AND r.user_id = $2
          AND d.id = $3
          AND d.consent_version = $5
          AND r.request_key = $7
          AND r.state = 'reserved'
          AND u.role = 'student'
          AND u.verified_at IS NOT NULL
          AND u.suspended_at IS NULL
          AND o.status <> 'draft'
        ON CONFLICT (run_id) DO NOTHING
        RETURNING run_id
        """,
        claim.run_id,
        claim.identity.student_id,
        claim.cv_document_id,
        claim.identity.opportunity_id,
        claim.consent_version,
        claim.requirements_digest,
        str(claim.identity.key),
    )

    return saved is not None


async def read_claim(
    connection: Connection,
    run_id: UUID,
) -> ClaimSnapshot | None:
    row = await connection.fetchrow(
        """
        SELECT c.*, r.request_key,
               c.dispatched_at IS NOT NULL AS dispatched,
               c.lease_until <= clock_timestamp() AS expired
        FROM cv_adaptor_claims AS c
        JOIN credit_cv_runs AS r ON r.id = c.run_id
        WHERE c.run_id = $1
          AND r.state = 'reserved'
        """,
        run_id,
    )

    if row is None:
        return None

    return ClaimSnapshot(
        claim=RunClaim(
            identity=RequestIdentity(
                row["student_id"],
                UUID(row["request_key"]),
                row["opportunity_id"],
            ),
            run_id=row["run_id"],
            cv_document_id=row["cv_document_id"],
            consent_version=row["consent_version"],
            requirements_digest=row["requirements_digest"],
        ),
        dispatched=row["dispatched"],
        expired=row["expired"],
    )


async def mark_dispatched(
    connection: Connection,
    claim: RunClaim,
) -> bool:
    """Record one dispatch, after the caller revalidates current policy."""

    require_transaction(connection)

    updated = await connection.fetchval(
        """
        UPDATE cv_adaptor_claims AS c
        SET dispatched_at = clock_timestamp(),
            lease_until = clock_timestamp() + interval '5 minutes'
        FROM credit_cv_runs AS r
        WHERE c.run_id = r.id
          AND c.run_id = $1
          AND c.student_id = $2
          AND c.cv_document_id = $3
          AND c.opportunity_id = $4
          AND c.consent_version = $5
          AND c.requirements_digest = $6
          AND r.request_key = $7
          AND r.state = 'reserved'
          AND c.dispatched_at IS NULL
          AND c.lease_until > clock_timestamp()
        RETURNING c.run_id
        """,
        claim.run_id,
        claim.identity.student_id,
        claim.cv_document_id,
        claim.identity.opportunity_id,
        claim.consent_version,
        claim.requirements_digest,
        str(claim.identity.key),
    )

    return updated is not None


async def remove_terminal_claim(
    connection: Connection,
    run_id: UUID,
) -> bool:
    """Discard metadata only after the credit run reaches a terminal state."""

    require_transaction(connection)

    removed = await connection.fetchval(
        """
        DELETE FROM cv_adaptor_claims AS c
        USING credit_cv_runs AS r
        WHERE c.run_id = r.id
          AND c.run_id = $1
          AND r.state IN ('succeeded', 'failed')
        RETURNING c.run_id
        """,
        run_id,
    )

    return removed is not None


async def expired_claims(
    connection: Connection,
    *,
    limit: int = 50,
) -> list[UUID]:
    """Find recovery candidates; the recovery transaction rechecks expiry."""

    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid recovery batch size.")

    rows = await connection.fetch(
        """
        SELECT c.run_id
        FROM cv_adaptor_claims AS c
        JOIN credit_cv_runs AS r ON r.id = c.run_id
        WHERE c.lease_until <= clock_timestamp()
          AND r.state = 'reserved'
        ORDER BY c.lease_until, c.run_id
        LIMIT $1
        """,
        limit,
    )

    return [row["run_id"] for row in rows]
