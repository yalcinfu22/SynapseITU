"""Run enabled university imports once or at a configured interval."""

import argparse
import asyncio
import logging
import math
import os
from collections.abc import Awaitable, Callable
from uuid import uuid4

import httpx

from app.ai.config import AISettings
from app.ai.errors import AIError
from app.ai.llm import LLMGateway, OpenAICompatibleChatBackend
from app.university_import.catalogue import Catalogue, fetch_catalogue
from app.university_import.postgres import CatalogueResult, connect_database, sync_catalogue
from app.university_import.public_page import fetch_public_program

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 4
LOCK_KEY = "synapseitu.university_import"
DEFAULT_RETRY_DELAY = 1.0


def retry_delay(value: str) -> float:
    delay = float(value)
    if not math.isfinite(delay) or delay <= 0:
        raise ValueError("initial retry delay must be finite and positive")
    return delay


async def import_source(
    connection,
    source,
    client: httpx.AsyncClient,
    gateway: LLMGateway,
) -> CatalogueResult:
    if source["source_type"] == "dummy_api":
        async with httpx.AsyncClient(base_url=source["base_url"], timeout=10.0) as api:
            catalogue = await fetch_catalogue(api, source["external_university_id"])
        return await sync_catalogue(connection, source["id"], catalogue, archive_missing=True)

    program = await fetch_public_program(
        client,
        gateway,
        source["base_url"],
        source["external_university_id"] or str(source["institution_id"]),
    )
    # A single page does not establish whether other records have been removed.
    return await sync_catalogue(connection, source["id"], Catalogue([program], [], []))


def failure_reason(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    # Validation errors can contain upstream input values.
    return type(error).__name__


async def run_source(
    connection,
    run_id,
    source,
    importer: Callable[..., Awaitable[CatalogueResult]],
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    initial_delay: float = DEFAULT_RETRY_DELAY,
) -> bool:
    source_id = source["id"]
    # The database driver is installed in the agent/migration image.
    try:
        from asyncpg import (
            IntegrityConstraintViolationError,
            LockNotAvailableError,
            TransactionRollbackError,
        )
    except ModuleNotFoundError as error:
        if error.name != "asyncpg":
            raise
        source_errors = (httpx.HTTPError, AIError, ValueError)
    else:
        source_errors = (
            httpx.HTTPError,
            AIError,
            ValueError,
            IntegrityConstraintViolationError,
            LockNotAvailableError,
            TransactionRollbackError,
        )
    await connection.execute(
        "INSERT INTO import_source_runs (run_id, source_id, status) VALUES ($1, $2, 'running')",
        run_id,
        source_id,
    )
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with connection.transaction():
                counts = await importer(connection, source)
                await connection.execute(
                    """
                    UPDATE import_sources SET last_success_at = now() WHERE id = $1
                    """,
                    source_id,
                )
                await connection.execute(
                    """
                    UPDATE import_source_runs
                    SET status = 'succeeded', finished_at = now(), attempts = $3,
                        records_seen = $4, records_changed = $5, records_archived = $6
                    WHERE run_id = $1 AND source_id = $2
                    """,
                    run_id,
                    source_id,
                    attempt,
                    counts.seen,
                    counts.changed,
                    counts.archived,
                )
        except source_errors as error:
            reason = failure_reason(error)
        else:
            return True
        if attempt < MAX_ATTEMPTS:
            await sleep(initial_delay * 2 ** (attempt - 1))

    await connection.execute(
        """
        UPDATE import_source_runs
        SET status = 'failed', finished_at = now(), attempts = $3, error_reason = $4
        WHERE run_id = $1 AND source_id = $2
        """,
        run_id,
        source_id,
        MAX_ATTEMPTS,
        reason,
    )
    logger.warning("Source %s failed after %d attempts (%s)", source_id, MAX_ATTEMPTS, reason)
    return False


async def run_all(
    connection, importer, *, sleep=asyncio.sleep, initial_delay: float = DEFAULT_RETRY_DELAY
) -> str:
    if not await connection.fetchval("SELECT pg_try_advisory_lock(hashtext($1))", LOCK_KEY):
        return "skipped"
    run_id = uuid4()
    try:
        async with connection.transaction():
            # With the lock held, a running row from an earlier process was interrupted.
            await connection.execute(
                """
                UPDATE import_source_runs
                SET status = 'failed', finished_at = now(), error_reason = 'Interrupted'
                WHERE status = 'running'
                """
            )
            await connection.execute(
                """
                UPDATE import_runs SET outcome = 'failed', finished_at = now()
                WHERE outcome = 'running'
                """
            )
            await connection.execute(
                "INSERT INTO import_runs (id, outcome) VALUES ($1, 'running')", run_id
            )
        sources = await connection.fetch(
            """
            SELECT id, institution_id, source_type, base_url, external_university_id
            FROM import_sources WHERE enabled ORDER BY source_key
            """
        )
        successes = 0
        for source in sources:
            successes += await run_source(
                connection, run_id, source, importer, sleep=sleep, initial_delay=initial_delay
            )

        if not sources:
            outcome = "failed"
            logger.warning("No enabled university import sources")
        elif successes == len(sources):
            outcome = "succeeded"
        else:
            outcome = "partial" if successes else "failed"
        await connection.execute(
            "UPDATE import_runs SET outcome = $2, finished_at = now() WHERE id = $1",
            run_id,
            outcome,
        )
        return outcome
    finally:
        await connection.execute("SELECT pg_advisory_unlock(hashtext($1))", LOCK_KEY)


async def run_agent(interval: int | None, initial_delay: float = DEFAULT_RETRY_DELAY) -> int:
    settings = AISettings.from_env()
    async with httpx.AsyncClient(timeout=10.0) as client:
        gateway = LLMGateway(
            OpenAICompatibleChatBackend(settings, client),
            timeout_s=settings.llm_timeout_s,
            max_retries=0,  # retry the source as a whole, with bounded backoff
        )

        async def importer(connection, source):
            return await import_source(connection, source, client, gateway)

        while True:
            connection = await connect_database()
            try:
                outcome = await run_all(connection, importer, initial_delay=initial_delay)
            finally:
                await connection.close()
            logger.info("University import run %s", outcome)
            if interval is None:
                return int(outcome in {"partial", "failed"})
            await asyncio.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interval-seconds", type=int, help="wait this long between runs; omit to run once"
    )
    parser.add_argument(
        "--retry-delay-seconds",
        type=retry_delay,
        default=os.environ.get("UNIVERSITY_IMPORT_RETRY_DELAY_SECONDS", "1"),
        help="initial retry delay (doubles for each retry; default: 1 second)",
    )
    args = parser.parse_args()
    if args.interval_seconds is not None and args.interval_seconds <= 0:
        parser.error("--interval-seconds must be positive")
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(asyncio.run(run_agent(args.interval_seconds, args.retry_delay_seconds)))


if __name__ == "__main__":
    main()
