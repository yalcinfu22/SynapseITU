"""PostgreSQL CV summary leases, retries and stale-result protection."""

import asyncio
import json
import os
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_cv_db_repository import (
    PDF,
    SyntheticExtractor,
)
from test_cv_db_repository import database_url as database_url
from test_cv_db_repository import new_student as new_student
from test_cv_db_repository import sessions as sessions
from test_cv_db_repository import transactions as transactions
from test_database_baseline import psql

from app.ai import AISettings
from app.ai.llm import LLMGateway, OpenAICompatibleChatBackend
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL, LocalCvChatBackend
from app.cv_summary.models import CvSummary, CvSummaryResult
from app.cv_summary.service import CvSummaryService
from app.profiles.cv_consent import (
    CvConsentPolicy,
    CvConsentRequest,
)
from app.profiles.cv_service import CvDocumentService
from app.profiles.cv_storage import LocalPrivateCvStorage
from app.profiles.cv_summary_db_repository import (
    create_summary_transactions,
)
from app.profiles.cv_summary_reader import CvSummaryReader
from app.profiles.cv_summary_repository import (
    MAX_SUMMARY_ATTEMPTS,
)
from app.profiles.cv_summary_worker import CvSummaryWorker
from app.profiles.service import ProfileAccessDenied

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with Compose running",
)

REPO_ROOT = Path(__file__).resolve().parents[3]

SUMMARY_UP = REPO_ROOT / "backend" / "migrations" / "cv_summary_jobs.up.sql"

SUMMARY_DOWN = REPO_ROOT / "backend" / "migrations" / "cv_summary_jobs.down.sql"

LEASE = timedelta(minutes=5)

RETRY_DELAY = timedelta(minutes=5)

READY = CvSummaryResult(
    status="ready",
    summary=CvSummary(
        skills=["Python"],
        interests=["computer engineering"],
    ),
)

PENDING = CvSummaryResult(status="pending")
UNSUPPORTED = CvSummaryResult(status="unsupported")
EXHAUSTED = CvSummaryResult(status="exhausted")


@pytest.fixture
def summary_schema(database_url):
    """Extend the disposable private CV database."""

    psql(
        database_url.database,
        "--single-transaction",
        "-f",
        "-",
        sql_input=SUMMARY_UP.read_text(encoding="utf-8"),
    )


@pytest.fixture
def summary_transactions(
    sessions,
    summary_schema,
):
    return create_summary_transactions(sessions)


class Switches:
    """Synthetic administration feature switch."""

    def __init__(self):
        self.enabled = True

    async def is_on(self, feature):
        assert feature == "cv_summary"

        return self.enabled


class Generator:
    """Synthetic WBS-4.2 generator; no external AI calls."""

    def allows_cv_processing(self, *, external_services):
        return not external_services

    def __init__(self):
        self.result = READY
        self.calls = []
        self.on_generate = None
        self.error = None

    async def generate(self, cv_text, *, before_attempt=None, after_attempt=None):
        if before_attempt is not None and not await before_attempt():
            return PENDING
        self.calls.append(cv_text)

        if self.on_generate is not None:
            await self.on_generate()

        if self.error is not None:
            raise self.error

        if after_attempt is not None:
            await after_attempt()
        return self.result


class Harness:
    def __init__(
        self,
        *,
        user_id,
        sessions,
        transactions,
        summary_transactions,
        storage,
    ):
        self.user_id = user_id
        self.sessions = sessions
        self.transactions = transactions
        self.summary_transactions = summary_transactions
        self.storage = storage

        self.policy = CvConsentPolicy(
            revision="summary-integration-v1",
            external_services=(),
        )

        self.consent = CvConsentRequest(
            accepted=True,
            consent_version=self.policy.version,
        )

        self.switches = Switches()
        self.generator = Generator()
        self.extractor = SyntheticExtractor()

        self.service = CvDocumentService(
            transactions=transactions,
            storage=storage,
            extractor=self.extractor,
            consent_policy=self.policy,
            upload_window=LEASE,
        )

        self.reader = CvSummaryReader(
            transactions=summary_transactions,
            consent_policy=self.policy,
        )

        self.worker = CvSummaryWorker(
            transactions=summary_transactions,
            storage=storage,
            extractor=self.extractor,
            generator=self.generator,
            switches=self.switches,
            consent_policy=self.policy,
            lease_duration=LEASE,
            retry_delay=RETRY_DELAY,
        )

    async def upload(self):
        return await self.service.upload(
            self.user_id,
            content=PDF,
            consent=self.consent,
        )

    async def claim(self):
        async with self.summary_transactions() as repository:
            return await repository.claim_next(
                consent_version=self.policy.version,
                lease_duration=LEASE,
            )

    async def finish(self, claim, result=READY):
        async with self.summary_transactions() as repository:
            return await repository.finish(
                claim,
                result,
                retry_delay=RETRY_DELAY,
            )

    async def execute(self, statement, **parameters):
        async with self.sessions.begin() as session:
            await session.execute(
                text(statement),
                parameters,
            )

    async def scalar(self, statement, **parameters):
        async with self.sessions.begin() as session:
            result = await session.execute(
                text(statement),
                parameters,
            )

            return result.scalar_one()

    async def make_retry_due(self, document_id):
        """Advance durable test state without using sleep."""

        await self.execute(
            """
            UPDATE cv_summaries
            SET next_attempt_at =
                clock_timestamp() - interval '1 second'
            WHERE cv_document_id = :id
            """,
            id=document_id,
        )

    async def expire_lease(self, document_id):
        await self.execute(
            """
            UPDATE cv_summaries
            SET lease_until =
                clock_timestamp() - interval '1 second'
            WHERE cv_document_id = :id
            """,
            id=document_id,
        )

    async def attempts(self, document_id):
        return await self.scalar(
            """
            SELECT attempt_count
            FROM cv_summaries
            WHERE cv_document_id = :id
            """,
            id=document_id,
        )


@pytest.fixture
async def harness(
    sessions,
    transactions,
    summary_transactions,
    new_student,
    tmp_path,
):
    user_id = await new_student()

    storage = LocalPrivateCvStorage(
        tmp_path / "private-cvs",
    )

    return Harness(
        user_id=user_id,
        sessions=sessions,
        transactions=transactions,
        summary_transactions=summary_transactions,
        storage=storage,
    )


async def test_missing_cv_has_no_summary(harness):
    assert (
        await harness.reader.get(
            harness.user_id,
        )
        is None
    )

    assert (
        await harness.reader.text(
            str(harness.user_id),
        )
        is None
    )

    assert await harness.worker.run_once() == "idle"

    assert harness.generator.calls == []


async def test_upload_creates_unclaimed_pending_summary(harness):
    document = await harness.upload()

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert await harness.attempts(document.id) == 0

    assert (
        await harness.reader.text(
            str(harness.user_id),
        )
        is None
    )

    assert harness.generator.calls == []


async def test_worker_generates_and_persists_ready_summary(harness):
    document = await harness.upload()

    assert await harness.worker.run_once() == "ready"

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == READY
    )

    assert await harness.attempts(document.id) == 1

    assert harness.generator.calls == [
        "Skills: Python\nInterests: computer engineering",
    ]

    assert await harness.reader.text(
        str(harness.user_id),
    ) == ('{"skills":["Python"],"interests":["computer engineering"]}')

    assert await harness.worker.run_once() == "idle"

    assert len(harness.generator.calls) == 1

    assert (
        harness.storage.read(
            document.storage_key,
        )
        == PDF
    )


async def test_empty_ready_summary_is_not_missing(harness):
    await harness.upload()

    harness.generator.result = CvSummaryResult(
        status="ready",
        summary=CvSummary(
            skills=[],
            interests=[],
        ),
    )

    assert await harness.worker.run_once() == "ready"

    assert (
        await harness.reader.text(
            str(harness.user_id),
        )
        == '{"skills":[],"interests":[]}'
    )


async def test_disabled_feature_does_not_claim_attempt(harness):
    document = await harness.upload()

    harness.switches.enabled = False

    assert await harness.worker.run_once() == "disabled"

    assert await harness.attempts(document.id) == 0

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert harness.generator.calls == []

    harness.switches.enabled = True

    assert await harness.worker.run_once() == "ready"

    assert await harness.attempts(document.id) == 1


async def test_unconfigured_policy_does_not_claim_attempt(harness):
    document = await harness.upload()

    worker = CvSummaryWorker(
        transactions=harness.summary_transactions,
        storage=harness.storage,
        extractor=harness.extractor,
        generator=harness.generator,
        switches=harness.switches,
        consent_policy=None,
        lease_duration=LEASE,
        retry_delay=RETRY_DELAY,
    )

    assert await worker.run_once() == "not_configured"

    assert await harness.attempts(document.id) == 0

    assert harness.generator.calls == []


async def test_obsolete_consent_prevents_processing_and_reading(harness):
    document = await harness.upload()

    new_policy = CvConsentPolicy(
        revision="summary-integration-v2",
        external_services=(),
    )

    worker = CvSummaryWorker(
        transactions=harness.summary_transactions,
        storage=harness.storage,
        extractor=harness.extractor,
        generator=harness.generator,
        switches=harness.switches,
        consent_policy=new_policy,
        lease_duration=LEASE,
        retry_delay=RETRY_DELAY,
    )

    reader = CvSummaryReader(
        transactions=harness.summary_transactions,
        consent_policy=new_policy,
    )

    assert await worker.run_once() == "idle"

    assert await harness.attempts(document.id) == 0

    assert harness.generator.calls == []

    # A previously ready summary must not become available
    # under an incompatible current processing policy.
    assert await harness.worker.run_once() == "ready"

    assert (
        await reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert (
        await reader.text(
            str(harness.user_id),
        )
        is None
    )


async def test_retry_budget_is_durable_and_exhausted(harness):
    document = await harness.upload()

    harness.generator.result = PENDING

    for attempt in range(1, MAX_SUMMARY_ATTEMPTS + 1):
        outcome = await harness.worker.run_once()

        expected = "exhausted" if attempt == MAX_SUMMARY_ATTEMPTS else "retry_scheduled"

        assert outcome == expected

        assert await harness.attempts(document.id) == attempt

        assert (
            await harness.reader.get(
                harness.user_id,
            )
            == (EXHAUSTED if attempt == MAX_SUMMARY_ATTEMPTS else PENDING)
        )

        # The durable next-attempt time prevents immediate retry.
        assert await harness.worker.run_once() == "idle"

        await harness.make_retry_due(document.id)

    # Even when the next-attempt time is due, the exhausted
    # attempt budget must prevent further generation.
    assert await harness.worker.run_once() == "idle"

    assert len(harness.generator.calls) == MAX_SUMMARY_ATTEMPTS

    assert (
        harness.storage.read(
            document.storage_key,
        )
        == PDF
    )


async def test_pending_summary_can_later_become_ready(harness):
    document = await harness.upload()

    harness.generator.result = PENDING

    assert await harness.worker.run_once() == "retry_scheduled"

    assert await harness.worker.run_once() == "idle"

    await harness.make_retry_due(document.id)

    harness.generator.result = READY

    assert await harness.worker.run_once() == "ready"

    assert await harness.attempts(document.id) == 2

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == READY
    )


async def test_missing_private_file_schedules_retry(harness):
    document = await harness.upload()

    harness.storage.delete(
        document.storage_key,
    )

    assert await harness.worker.run_once() == "retry_scheduled"

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert await harness.attempts(document.id) == 1

    assert harness.generator.calls == []


async def test_concurrent_claims_skip_locked_summary(harness):
    document = await harness.upload()

    async with harness.summary_transactions() as first:
        claim = await first.claim_next(
            consent_version=harness.policy.version,
            lease_duration=LEASE,
        )

        assert claim is not None
        assert claim.document_id == document.id

        async with harness.summary_transactions() as second:
            duplicate = await asyncio.wait_for(
                second.claim_next(
                    consent_version=harness.policy.version,
                    lease_duration=LEASE,
                ),
                timeout=5,
            )

            assert duplicate is None

    assert await harness.claim() is None

    assert await harness.attempts(document.id) == 1


async def test_expired_claim_is_replaced_with_new_token(harness):
    document = await harness.upload()

    first = await harness.claim()

    assert first is not None
    assert first.attempt_count == 1

    assert await harness.claim() is None

    await harness.expire_lease(document.id)

    # An expired claim cannot publish a result.
    assert not await harness.finish(first)

    second = await harness.claim()

    assert second is not None
    assert second.document_id == first.document_id

    assert second.token != first.token
    assert second.attempt_count == 2

    assert not await harness.finish(first)

    assert await harness.finish(second)

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == READY
    )

    # Finishing the same claim twice is not allowed.
    assert not await harness.finish(second)


async def test_worker_crash_leaves_recoverable_claim(harness):
    document = await harness.upload()

    harness.generator.error = RuntimeError(
        "Synthetic unexpected worker failure.",
    )

    with pytest.raises(
        RuntimeError,
        match="Synthetic unexpected worker failure",
    ):
        await harness.worker.run_once()

    assert await harness.attempts(document.id) == 1

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert await harness.worker.run_once() == "idle"

    await harness.expire_lease(document.id)

    harness.generator.error = None

    assert await harness.worker.run_once() == "ready"

    assert await harness.attempts(document.id) == 2


@pytest.mark.parametrize(
    "action",
    [
        "replace",
        "delete",
        "delete_account",
        "suspend_account",
    ],
)
async def test_stale_claim_cannot_publish_summary(
    harness,
    action,
):
    original = await harness.upload()

    claim = await harness.claim()

    assert claim is not None

    replacement = None

    if action == "replace":
        replacement = await harness.upload()

    elif action == "delete":
        assert await harness.service.delete(
            harness.user_id,
        )

    elif action == "delete_account":
        await harness.execute(
            """
            DELETE FROM users
            WHERE id = :id
            """,
            id=harness.user_id,
        )

    else:
        await harness.execute(
            """
            UPDATE users
            SET suspended_at = clock_timestamp()
            WHERE id = :id
            """,
            id=harness.user_id,
        )

    async with harness.summary_transactions() as repository:
        assert not await repository.is_current(claim)

    assert not await harness.finish(claim)

    old_count = await harness.scalar(
        """
        SELECT count(*)
        FROM cv_summaries
        WHERE cv_document_id = :id
        """,
        id=original.id,
    )

    if action == "suspend_account":
        assert old_count == 1

        with pytest.raises(ProfileAccessDenied):
            await harness.reader.get(
                harness.user_id,
            )

        assert await harness.worker.run_once() == "idle"

    else:
        assert old_count == 0

    if replacement is not None:
        assert (
            await harness.reader.get(
                harness.user_id,
            )
            == PENDING
        )

        assert (
            await harness.attempts(
                replacement.id,
            )
            == 0
        )


async def test_replacement_during_generation_rejects_old_result(harness):
    original = await harness.upload()

    async def replace():
        await harness.upload()

    harness.generator.on_generate = replace

    assert await harness.worker.run_once() == "stale"

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert (
        await harness.scalar(
            """
        SELECT count(*)
        FROM cv_summaries
        WHERE cv_document_id = :id
        """,
            id=original.id,
        )
        == 0
    )

    harness.generator.on_generate = None

    assert await harness.worker.run_once() == "ready"

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == READY
    )


async def test_feature_disabled_during_generation_keeps_pending(harness):
    document = await harness.upload()

    async def disable():
        harness.switches.enabled = False

    harness.generator.on_generate = disable

    assert await harness.worker.run_once() == "retry_scheduled"

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    assert await harness.attempts(document.id) == 1

    assert await harness.worker.run_once() == "disabled"


async def test_finish_rollback_preserves_processing_claim(harness):
    await harness.upload()

    claim = await harness.claim()

    assert claim is not None

    with pytest.raises(
        RuntimeError,
        match="Synthetic commit failure",
    ):
        async with harness.summary_transactions() as repository:
            assert await repository.finish(
                claim,
                READY,
                retry_delay=RETRY_DELAY,
            )

            raise RuntimeError(
                "Synthetic commit failure.",
            )

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == PENDING
    )

    # The failed transaction must not consume the claim.
    assert await harness.finish(claim)

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == READY
    )


async def test_exhausted_crashed_claim_cannot_be_reclaimed(harness):
    document = await harness.upload()

    for attempt in range(1, MAX_SUMMARY_ATTEMPTS + 1):
        claim = await harness.claim()

        assert claim is not None
        assert claim.attempt_count == attempt

        # A live final claim is still processing, not exhausted.
        assert await harness.reader.get(harness.user_id) == PENDING
        await harness.expire_lease(document.id)

    assert await harness.claim() is None

    assert not await harness.finish(claim)

    assert (
        await harness.reader.get(
            harness.user_id,
        )
        == EXHAUSTED
    )


def test_empty_summary_schema_can_downgrade_and_upgrade(
    database_url,
    summary_schema,
):
    psql(
        database_url.database,
        "--single-transaction",
        "-f",
        "-",
        sql_input=SUMMARY_DOWN.read_text(encoding="utf-8"),
    )

    psql(
        database_url.database,
        "--single-transaction",
        "-f",
        "-",
        sql_input=SUMMARY_UP.read_text(encoding="utf-8"),
    )


@pytest.mark.parametrize(
    "disable_stage",
    [
        "after_claim",
        "during_extraction",
    ],
)
async def test_disabled_before_generation_preserves_attempt_budget(
    harness,
    monkeypatch,
    disable_stage,
):
    document = await harness.upload()

    original_is_on = harness.switches.is_on
    original_extract = harness.worker._extract

    switch_checks = 0

    async def controlled_is_on(feature):
        nonlocal switch_checks

        switch_checks += 1

        if disable_stage == "after_claim" and switch_checks == 2:
            harness.switches.enabled = False

        return await original_is_on(feature)

    def controlled_extract(claim):
        extracted_text = original_extract(claim)

        if disable_stage == "during_extraction":
            harness.switches.enabled = False

        return extracted_text

    monkeypatch.setattr(
        harness.switches,
        "is_on",
        controlled_is_on,
    )

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        controlled_extract,
    )

    outcome = await harness.worker.run_once()

    assert harness.generator.calls == []

    assert await harness.reader.get(harness.user_id) == PENDING

    assert await harness.attempts(document.id) == 0

    assert outcome == "disabled"

    assert await harness.scalar(
        """
        SELECT claim_token IS NULL
           AND lease_until IS NULL
        FROM cv_summaries
        WHERE cv_document_id = :id
        """,
        id=document.id,
    )

    # Re-enabling the feature must allow normal processing.
    monkeypatch.setattr(
        harness.switches,
        "is_on",
        original_is_on,
    )

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        original_extract,
    )

    harness.switches.enabled = True

    await harness.make_retry_due(document.id)

    assert await harness.worker.run_once() == "ready"

    assert await harness.attempts(document.id) == 1

    assert len(harness.generator.calls) == 1


async def release_unused(harness, claim):
    async with harness.summary_transactions() as repository:
        return await repository.release_unused_claim(
            claim,
            retry_delay=RETRY_DELAY,
        )


async def test_unused_claim_release_is_exactly_once(harness):
    document = await harness.upload()

    first = await harness.claim()

    assert first is not None
    assert await harness.attempts(document.id) == 1

    assert await release_unused(harness, first)

    assert await harness.attempts(document.id) == 0

    # The same release must never refund twice.
    assert not await release_unused(harness, first)
    assert await harness.attempts(document.id) == 0

    # The release preserves the retry delay.
    assert await harness.claim() is None

    await harness.make_retry_due(document.id)

    second = await harness.claim()

    assert second is not None
    assert second.token != first.token
    assert second.attempt_count == 1

    # The old token cannot refund or finish the newer claim.
    assert not await release_unused(harness, first)
    assert not await harness.finish(first)

    assert await harness.attempts(document.id) == 1

    assert await harness.finish(second)

    assert await harness.reader.get(harness.user_id) == READY


async def test_expired_claim_cannot_refund_attempt(harness):
    document = await harness.upload()

    first = await harness.claim()

    assert first is not None

    await harness.expire_lease(document.id)

    assert not await release_unused(harness, first)

    assert await harness.attempts(document.id) == 1

    second = await harness.claim()

    assert second is not None
    assert second.attempt_count == 2
    assert second.token != first.token

    assert not await release_unused(harness, first)

    assert await harness.attempts(document.id) == 2

    assert await harness.finish(second)


async def test_unused_claim_release_rollback_is_atomic(harness):
    document = await harness.upload()

    claim = await harness.claim()

    assert claim is not None

    with pytest.raises(
        RuntimeError,
        match="Synthetic release rollback",
    ):
        async with harness.summary_transactions() as repository:
            assert await repository.release_unused_claim(
                claim,
                retry_delay=RETRY_DELAY,
            )

            raise RuntimeError("Synthetic release rollback")

    # The refund and token release must both roll back.
    assert await harness.attempts(document.id) == 1

    async with harness.summary_transactions() as repository:
        assert await repository.is_current(claim)

    assert await release_unused(harness, claim)

    assert await harness.attempts(document.id) == 0


@pytest.mark.parametrize(
    "action",
    [
        "replace",
        "delete",
        "delete_account",
        "suspend_account",
    ],
)
async def test_invalidated_claim_cannot_refund_attempt(
    harness,
    action,
):
    original = await harness.upload()

    claim = await harness.claim()

    assert claim is not None

    replacement = None

    if action == "replace":
        replacement = await harness.upload()

    elif action == "delete":
        assert await harness.service.delete(harness.user_id)

    elif action == "delete_account":
        await harness.execute(
            """
            DELETE FROM users
            WHERE id = :id
            """,
            id=harness.user_id,
        )

    else:
        await harness.execute(
            """
            UPDATE users
            SET suspended_at = clock_timestamp()
            WHERE id = :id
            """,
            id=harness.user_id,
        )

    assert not await release_unused(harness, claim)

    if action == "suspend_account":
        assert await harness.attempts(original.id) == 1

    else:
        assert (
            await harness.scalar(
                """
            SELECT count(*)
            FROM cv_summaries
            WHERE cv_document_id = :id
            """,
                id=original.id,
            )
            == 0
        )

    if replacement is not None:
        assert await harness.attempts(replacement.id) == 0

    assert harness.generator.calls == []


async def test_repeated_pre_generation_disables_do_not_exhaust_budget(
    harness,
    monkeypatch,
):
    document = await harness.upload()

    original_is_on = harness.switches.is_on

    checks = 0

    async def disable_after_claim(feature):
        nonlocal checks

        checks += 1

        if checks == 2:
            harness.switches.enabled = False

        return await original_is_on(feature)

    monkeypatch.setattr(
        harness.switches,
        "is_on",
        disable_after_claim,
    )

    for _ in range(MAX_SUMMARY_ATTEMPTS + 2):
        checks = 0
        harness.switches.enabled = True

        await harness.make_retry_due(document.id)

        assert await harness.worker.run_once() == "disabled"

        assert await harness.attempts(document.id) == 0

        assert await harness.reader.get(harness.user_id) == PENDING

    assert harness.generator.calls == []

    monkeypatch.setattr(
        harness.switches,
        "is_on",
        original_is_on,
    )

    harness.switches.enabled = True

    await harness.make_retry_due(document.id)

    assert await harness.worker.run_once() == "ready"

    assert await harness.attempts(document.id) == 1

    assert len(harness.generator.calls) == 1


@pytest.mark.parametrize(
    "private_text",
    [
        (
            "Synthetic Private Student\n"
            "12345678901\n"
            "0555 123 45 67\n"
            "Synthetic Private Address\n"
            "Skills: Python\n"
            "Interests: computer engineering"
        ),
        (
            "Skills: Python, Synthetic Private Name\n"
            "Interests: computer engineering\n"
            "Medical information: SYNTHETIC_PRIVATE_MEDICAL_MARKER"
        ),
        (
            "References: not available\n"
            "Skills: Python\n"
            "Interests: computer engineering"
        ),
        (
            "Email: private@example.invalid\n"
            "Skills: Python\n"
            "Interests: computer engineering\n"
            "Personal identifier: SYNTHETIC_PRIVATE_ID"
        ),
    ],
)
async def test_worker_sends_only_necessary_cv_evidence(
    harness,
    monkeypatch,
    private_text,
):
    document = await harness.upload()

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        lambda claim: private_text,
    )

    assert await harness.worker.run_once() == "ready"

    assert harness.generator.calls == [
        "Skills: Python\nInterests: computer engineering",
    ]

    assert await harness.reader.get(harness.user_id) == READY

    assert await harness.attempts(document.id) == 1


@pytest.mark.parametrize(
    "unsupported_text",
    [
        ("Synthetic Private Student\n12345678901\n0555 123 45 67"),
        "Skills: Synthetic Private Name",
        ("Target job requirements (not my qualifications)\nSkills: Python"),
        "Skills: No experience with Python, SQL",
        ("Another person's qualifications\nSkills: Python"),
        ("Learning goals\nSkills: Python"),
        "Sahip olmad\u0131\u011f\u0131m beceriler:\nBeceriler: Python",
        "Sahip olmadigim beceriler:\nBeceriler: Python",
        "Skills: Python\n\nBeceriler bana ait degil.",
        "Skills: Python\n\nThe skills belong to my friend.",
        "Unclassified qualifications:\nSkills: Python",
        "Unclassified source:\n\nInterests: Robotics",
        "Skills: Python\n\nBeceriler bana ait de\u011fil.",
        "Skills: Python\n\nNot my own qualifications.",
    ],
)
async def test_worker_does_not_dispatch_unsupported_cv_text(
    harness,
    monkeypatch,
    unsupported_text,
):
    document = await harness.upload()

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        lambda claim: unsupported_text,
    )

    outcome = await harness.worker.run_once()

    assert harness.generator.calls == []

    assert await harness.reader.get(harness.user_id) == UNSUPPORTED

    assert outcome == "unsupported"

    assert await harness.attempts(document.id) == 1
    assert await harness.worker.run_once() == "idle"
    assert await harness.claim() is None
    assert await harness.reader.text(str(harness.user_id)) is None
    assert harness.storage.read(document.storage_key) == PDF
    assert harness.generator.calls == []


async def test_replacement_restarts_unsupported_summary(harness, monkeypatch):
    document = await harness.upload()
    with monkeypatch.context() as patch:
        patch.setattr(harness.worker, "_extract", lambda claim: "Not my own qualifications.")
        assert await harness.worker.run_once() == "unsupported"
    replacement = await harness.upload()
    assert replacement.id != document.id
    assert await harness.reader.get(harness.user_id) == PENDING
    assert await harness.worker.run_once() == "ready"
    assert await harness.reader.get(harness.user_id) == READY


@pytest.mark.parametrize(
    "invalid_reply",
    [
        "SYNTHETIC_PRIVATE_RESPONSE_MARKER",
        json.dumps(
            {
                "skills": ["Python"],
                "interests": [],
                "SYNTHETIC_PRIVATE_FIELD_MARKER": True,
            }
        ),
        json.dumps(
            {
                "skills": "SYNTHETIC_PRIVATE_VALUE_MARKER",
                "interests": [],
            }
        ),
    ],
)
async def test_actual_summary_http_retry_is_minimized(
    harness,
    monkeypatch,
    invalid_reply,
):
    document = await harness.upload()

    extracted = (
        "SYNTHETIC_PRIVATE_STUDENT_MARKER\n"
        "12345678901\n"
        "0555 123 45 67\n"
        "Email: private@example.invalid\n"
        "Skills: Python, Synthetic Private Name\n"
        "Interests: computer engineering\n"
        "Medical information: SYNTHETIC_PRIVATE_MEDICAL_MARKER"
    )

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        lambda claim: extracted,
    )

    requests = []

    valid_reply = READY.summary.model_dump_json()

    replies = [invalid_reply, valid_reply]

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": replies.pop(0),
                        },
                    },
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                },
            },
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(respond),
    )
    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        outcome = await harness.worker.run_once()

    assert outcome == "ready"

    assert len(requests) == 2

    assert await harness.attempts(document.id) == 1

    assert await harness.reader.get(harness.user_id) == READY

    evidence = "Skills: Python\nInterests: computer engineering"

    assert requests[0]["messages"][1] == {
        "role": "user",
        "content": evidence,
    }

    # Inspect the entire serialized request, not just
    # the original user prompt.
    for payload in requests:
        serialized = json.dumps(
            payload,
            ensure_ascii=False,
        )

        assert "SYNTHETIC_PRIVATE_" not in serialized
        assert "Synthetic Private Name" not in serialized
        assert "12345678901" not in serialized
        assert "0555 123 45 67" not in serialized
        assert "private@example.invalid" not in serialized

        # Model-controlled response text must not become
        # part of a subsequent outbound conversation.
        assert all(message["role"] != "assistant" for message in payload["messages"])

        assert payload["messages"][1]["content"] == evidence


async def test_actual_summary_http_provider_retry_preserves_evidence(
    harness,
    monkeypatch,
):
    document = await harness.upload()

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        lambda claim: (
            "SYNTHETIC_PRIVATE_STUDENT_MARKER\nSkills: Python\nInterests: computer engineering"
        ),
    )

    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))

        if len(requests) == 1:
            return httpx.Response(
                503,
                json={
                    "error": "SYNTHETIC_PRIVATE_PROVIDER_MARKER",
                },
            )

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": READY.summary.model_dump_json(),
                        },
                    },
                ],
            },
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(respond),
    )
    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        assert await harness.worker.run_once() == "ready"

    assert len(requests) == 2

    assert requests[0] == requests[1]

    for payload in requests:
        assert "SYNTHETIC_PRIVATE_" not in json.dumps(payload)

    assert await harness.attempts(document.id) == 1

    assert await harness.reader.get(harness.user_id) == READY


@pytest.mark.parametrize(
    "generated_summary",
    [
        CvSummary(
            skills=["Python", "computer engineering"],
            interests=["computer engineering", "Python"],
        ),
        CvSummary(
            skills=["Python", "Docker"],
            interests=["computer engineering", "Cybersecurity"],
        ),
        CvSummary(
            skills=["Python"],
            interests=["computer engineering", "engineering"],
        ),
        CvSummary(
            skills=["Python", "SYNTHETIC_PRIVATE_OUTPUT_MARKER"],
            interests=["computer engineering"],
        ),
    ],
)
async def test_persisted_summary_is_restricted_to_selected_evidence(
    harness,
    monkeypatch,
    generated_summary,
):
    document = await harness.upload()

    monkeypatch.setattr(
        harness.worker,
        "_extract",
        lambda claim: "Skills: Python\nInterests: computer engineering",
    )

    harness.generator.result = CvSummaryResult(
        status="ready",
        summary=generated_summary,
    )

    outcome = await harness.worker.run_once()

    if outcome != "ready":
        diagnostic = await harness.scalar(
            """
            SELECT (
                SELECT jsonb_build_object(
                    'status', summary.status,
                    'attempt_count', summary.attempt_count,
                    'next_attempt_at', summary.next_attempt_at,
                    'database_now', clock_timestamp(),
                    'retry_due',
                        summary.next_attempt_at <= clock_timestamp(),
                    'has_claim', summary.claim_token IS NOT NULL,
                    'lease_until', summary.lease_until,
                    'consent_matches',
                        document.consent_version = :version,
                    'role', account.role,
                    'verified', account.verified_at IS NOT NULL,
                    'suspended', account.suspended_at IS NOT NULL
                )
                FROM cv_documents AS document
                LEFT JOIN cv_summaries AS summary
                    ON summary.cv_document_id = document.id
                LEFT JOIN users AS account
                    ON account.id = document.user_id
                WHERE document.id = :id
            )
            """,
            id=document.id,
            version=harness.policy.version,
        )

        pytest.fail(
            f"Unexpected summary worker outcome: {outcome}; claim diagnostics: {diagnostic}"
        )

    assert await harness.reader.get(harness.user_id) == READY

    assert await harness.attempts(document.id) == 1


@pytest.mark.parametrize(
    "base_url, trust_env, follow_redirects",
    [
        (
            "https://external-provider.invalid/v1",
            False,
            False,
        ),
        (
            "http://localhost.external-provider.invalid/v1",
            False,
            False,
        ),
        (
            "http://127.0.0.1:11434/v1",
            True,
            False,
        ),
        (
            "http://127.0.0.1:11434/v1",
            False,
            True,
        ),
        (
            "http://127.0.0.1:11434@external-provider.invalid/v1",
            False,
            False,
        ),
    ],
)
async def test_local_consent_rejects_unapproved_summary_recipient(
    harness,
    monkeypatch,
    base_url,
    trust_env,
    follow_redirects,
):
    document = await harness.upload()

    # The student's accepted policy explicitly declares
    # local-only processing.
    assert harness.policy.external_services == ()

    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": READY.summary.model_dump_json(),
                        },
                    },
                ],
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond),
        trust_env=trust_env,
        follow_redirects=follow_redirects,
    ) as client:
        generator = CvSummaryService(
            LLMGateway(
                OpenAICompatibleChatBackend(
                    AISettings(llm_base_url=base_url),
                    client=client,
                ),
                max_retries=1,
            )
        )

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        outcome = await harness.worker.run_once()

    # Misconfiguration must prevent dispatch altogether.
    assert requests == []

    assert outcome == "not_configured"

    # Invalid recipient configuration must not exhaust
    # a student's durable processing budget.
    assert await harness.attempts(document.id) == 0

    assert await harness.reader.get(harness.user_id) == PENDING

    assert await harness.scalar(
        """
        SELECT claim_token IS NULL
           AND lease_until IS NULL
        FROM cv_summaries
        WHERE cv_document_id = :id
        """,
        id=document.id,
    )


async def test_local_consent_allows_approved_summary_recipient(
    harness,
    monkeypatch,
):
    document = await harness.upload()

    assert harness.policy.external_services == ()

    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": READY.summary.model_dump_json(),
                        },
                    },
                ],
            },
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(respond),
    )
    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        assert await harness.worker.run_once() == "ready"

    assert len(requests) == 1

    assert str(requests[0].url) == ("http://127.0.0.1:11434/v1/chat/completions")

    payload = json.loads(requests[0].content)

    assert payload["messages"][1]["content"] == ("Skills: Python\nInterests: computer engineering")

    assert await harness.attempts(document.id) == 1

    assert await harness.reader.get(harness.user_id) == READY


async def test_summary_unknown_generator_is_not_authorized(harness, monkeypatch):
    document = await harness.upload()

    class UnverifiedGenerator:
        async def generate(self, cv_text):
            pytest.fail("Unverified generator must not receive CV evidence")

    monkeypatch.setattr(harness.worker, "_generator", UnverifiedGenerator())
    assert await harness.worker.run_once() == "not_configured"
    assert await harness.attempts(document.id) == 0
    assert await harness.reader.get(harness.user_id) == PENDING


async def test_summary_external_policy_is_not_supported_yet(harness, monkeypatch):
    document = await harness.upload()
    policy = CvConsentPolicy(revision="external-test", external_services=("Example provider",))
    monkeypatch.setattr(harness.worker, "_consent_policy", policy)
    assert await harness.worker.run_once() == "not_configured"
    assert await harness.attempts(document.id) == 0
    assert harness.generator.calls == []


async def test_summary_owned_backend_rejects_external_destination(harness, monkeypatch):
    document = await harness.upload()
    requests = []

    def respond(request):
        requests.append(request)
        pytest.fail("Unapproved owned backend must not dispatch")

    backend = LocalCvChatBackend(
        AISettings(llm_base_url="https://external-provider.invalid/v1"),
        transport=httpx.MockTransport(respond),
    )
    async with backend.client:
        monkeypatch.setattr(
            harness.worker, "_generator", CvSummaryService(LLMGateway(backend, max_retries=1))
        )
        assert await harness.worker.run_once() == "not_configured"
    assert requests == []
    assert await harness.attempts(document.id) == 0
    assert await harness.reader.get(harness.user_id) == PENDING


async def test_summary_recipient_change_during_extraction_refunds_claim(harness, monkeypatch):
    document = await harness.upload()
    original_extract = harness.worker._extract
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": READY.summary.model_dump_json(),
                        }
                    }
                ]
            },
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )

    def change_recipient(claim):
        extracted = original_extract(claim)
        backend.settings = AISettings(llm_base_url="https://external.invalid/v1")
        return extracted

    async with backend.client:
        monkeypatch.setattr(
            harness.worker, "_generator", CvSummaryService(LLMGateway(backend, max_retries=1))
        )
        monkeypatch.setattr(harness.worker, "_extract", change_recipient)
        assert await harness.worker.run_once() == "not_configured"

    assert requests == []
    assert await harness.attempts(document.id) == 0
    assert await harness.reader.get(harness.user_id) == PENDING
    assert await harness.scalar(
        """
        SELECT claim_token IS NULL AND lease_until IS NULL
        FROM cv_summaries WHERE cv_document_id = :id
        """,
        id=document.id,
    )


async def invalidate_summary_dispatch(harness, document, action):
    """Deterministically invalidate a claim without timing-based sleeps."""
    if action == "replace":
        await harness.upload()

    elif action == "delete":
        assert await harness.service.delete(harness.user_id)

    elif action == "delete_account":
        await harness.execute(
            "DELETE FROM users WHERE id = :id",
            id=harness.user_id,
        )

    elif action == "suspend_account":
        await harness.execute(
            """
            UPDATE users
            SET suspended_at = clock_timestamp()
            WHERE id = :id
            """,
            id=harness.user_id,
        )

    elif action == "expire_lease":
        await harness.expire_lease(document.id)

    elif action == "disable_feature":
        harness.switches.enabled = False

    else:
        raise AssertionError("Unknown synthetic invalidation action")


@pytest.mark.parametrize(
    "action",
    [
        "replace",
        "delete",
        "delete_account",
        "suspend_account",
        "expire_lease",
    ],
)
async def test_invalidation_after_last_current_check_prevents_dispatch(
    harness,
    monkeypatch,
    action,
):
    document = await harness.upload()

    original_is_on = harness.switches.is_on
    checks = 0

    async def controlled_is_on(feature):
        nonlocal checks
        checks += 1

        # The third switch check occurs after the worker's
        # existing post-extraction current-claim check.
        if checks == 3:
            await invalidate_summary_dispatch(
                harness,
                document,
                action,
            )

        return await original_is_on(feature)

    monkeypatch.setattr(
        harness.switches,
        "is_on",
        controlled_is_on,
    )

    outcome = await harness.worker.run_once()

    # A stale persistence result is insufficient.
    # The generator must not receive invalidated evidence.
    assert harness.generator.calls == []

    assert outcome == "stale"


@pytest.mark.parametrize(
    "action",
    [
        "replace",
        "delete",
        "delete_account",
        "suspend_account",
        "expire_lease",
        "disable_feature",
    ],
)
@pytest.mark.parametrize(
    "failure_kind",
    ["provider_error", "invalid_response"],
)
async def test_invalidation_between_http_attempts_prevents_retry(
    harness,
    monkeypatch,
    action,
    failure_kind,
):
    document = await harness.upload()

    requests = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        if len(requests) == 1:
            # The first request was already dispatched.
            # Invalidate its authorization before the retry.
            await invalidate_summary_dispatch(
                harness,
                document,
                action,
            )

            if failure_kind == "provider_error":
                return httpx.Response(
                    503,
                    json={"error": "Synthetic provider failure"},
                )

            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": "invalid synthetic response",
                            },
                        },
                    ],
                },
            )

        # The existing implementation will incorrectly
        # reach this branch during RED.
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": READY.summary.model_dump_json(),
                        },
                    },
                ],
            },
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(respond),
    )

    async with backend.client:
        generator = CvSummaryService(
            LLMGateway(
                backend,
                max_retries=1,
            )
        )

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        outcome = await harness.worker.run_once()

    # The initial request was permitted, but a second
    # request must not use invalidated authorization.
    assert len(requests) == 1

    if action == "disable_feature":
        assert outcome == "retry_scheduled"

        # An actual request consumed the processing attempt.
        assert await harness.attempts(document.id) == 1

        assert await harness.reader.get(harness.user_id) == PENDING

    else:
        assert outcome == "stale"


async def test_dispatch_admission_locks_student_and_summary(harness):
    document = await harness.upload()
    claim = await harness.claim()
    assert claim is not None

    async with harness.summary_transactions() as repository:
        assert await repository.authorize_dispatch(claim)

        # NOWAIT checks the held locks without relying on sleep-based races.
        for statement, identity in (
            ("SELECT id FROM users WHERE id = :id FOR UPDATE NOWAIT", harness.user_id),
            (
                "SELECT cv_document_id FROM cv_summaries WHERE cv_document_id = :id FOR UPDATE NOWAIT",
                document.id,
            ),
        ):
            with pytest.raises(DBAPIError) as error:
                async with harness.sessions.begin() as session:
                    await session.execute(text(statement), {"id": identity})
            assert error.value.orig.sqlstate == "55P03"

    # Both locks must be released when admission completes.
    assert await harness.service.delete(harness.user_id)
    async with harness.summary_transactions() as repository:
        assert not await repository.authorize_dispatch(claim)


async def test_dispatch_admission_rejects_superseded_claim(harness):
    document = await harness.upload()
    old = await harness.claim()
    if old is None:
        diagnostic = await harness.scalar(
            """
            SELECT (
                SELECT jsonb_build_object(
                    'status', summary.status,
                    'attempt_count', summary.attempt_count,
                    'next_attempt_at', summary.next_attempt_at,
                    'database_now', clock_timestamp(),
                    'statement_time', statement_timestamp(),
                    'retry_due',
                        summary.next_attempt_at <= clock_timestamp(),
                    'has_claim', summary.claim_token IS NOT NULL,
                    'lease_until', summary.lease_until,
                    'consent_matches',
                        document.consent_version = :version,
                    'role', account.role,
                    'verified', account.verified_at IS NOT NULL,
                    'suspended', account.suspended_at IS NOT NULL
                )
                FROM cv_documents AS document
                LEFT JOIN cv_summaries AS summary
                    ON summary.cv_document_id = document.id
                LEFT JOIN users AS account
                    ON account.id = document.user_id
                WHERE document.id = :id
            )
            """,
            id=document.id,
            version=harness.policy.version,
        )
        pytest.fail(f"Initial claim unavailable; claim diagnostics: {diagnostic}")
    assert old is not None
    await harness.expire_lease(document.id)
    current = await harness.claim()
    assert current is not None
    assert old.token != current.token
    async with harness.summary_transactions() as repository:
        assert not await repository.authorize_dispatch(old)
        assert await repository.authorize_dispatch(current)
    assert await harness.attempts(document.id) == 2


async def test_dispatch_admission_refunds_disable_before_first_request(harness, monkeypatch):
    document = await harness.upload()
    requests = []

    def respond(request):
        requests.append(request)
        pytest.fail("Disabled first attempt must not reach HTTP transport")

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )
    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))
        original_generate = generator.generate

        async def disable_before_generate(evidence, *, before_attempt, after_attempt):
            harness.switches.enabled = False
            return await original_generate(
                evidence, before_attempt=before_attempt, after_attempt=after_attempt
            )

        monkeypatch.setattr(generator, "generate", disable_before_generate)
        monkeypatch.setattr(harness.worker, "_generator", generator)
        assert await harness.worker.run_once() == "disabled"
    assert requests == []
    assert await harness.attempts(document.id) == 0
    assert await harness.reader.get(harness.user_id) == PENDING
    assert await harness.scalar(
        """
        SELECT claim_token IS NULL AND lease_until IS NULL
        FROM cv_summaries WHERE cv_document_id = :id
        """,
        id=document.id,
    )


async def count_active_dispatch_receipts(harness, document):
    exists = await harness.scalar(
        """
        SELECT to_regclass(
            'public.cv_summary_dispatch_intents'
        ) IS NOT NULL
        """
    )

    if not exists:
        return 0

    return await harness.scalar(
        """
        SELECT count(*)
        FROM cv_summary_dispatch_intents
        WHERE owner_id = :owner
          AND cv_document_id = :document
        """,
        owner=harness.user_id,
        document=document.id,
    )


@pytest.mark.parametrize(
    "action",
    ["none", "delete", "delete_account"],
)
async def test_durable_dispatch_receipt_tracks_admitted_request(
    harness,
    monkeypatch,
    action,
):
    document = await harness.upload()
    observations = []
    requests = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        observations.append(await count_active_dispatch_receipts(harness, document))

        if action != "none":
            await invalidate_summary_dispatch(
                harness,
                document,
                action,
            )

        observations.append(await count_active_dispatch_receipts(harness, document))

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": READY.summary.model_dump_json(),
                        },
                    },
                ],
            },
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(respond),
    )

    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        outcome = await harness.worker.run_once()

    assert len(requests) == 1

    # Admission must be durably visible from another transaction
    # before the request is processed by the HTTP transport.
    #
    # Document and account deletion must not cascade-delete
    # the outstanding processing receipt.
    assert observations == [1, 1]

    if action == "none":
        assert outcome == "ready"
    else:
        assert outcome == "stale"

    # A completed HTTP response settles the application-level
    # in-flight receipt, not the provider's retention obligations.
    assert (
        await count_active_dispatch_receipts(
            harness,
            document,
        )
        == 0
    )


async def test_durable_dispatch_receipt_survives_interrupted_request(
    harness,
    monkeypatch,
):
    document = await harness.upload()
    observations = []

    async def respond(request: httpx.Request) -> httpx.Response:
        observations.append(await count_active_dispatch_receipts(harness, document))

        raise RuntimeError("Synthetic interruption after dispatch admission")

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(respond),
    )

    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))

        monkeypatch.setattr(
            harness.worker,
            "_generator",
            generator,
        )

        with pytest.raises(
            RuntimeError,
            match="Synthetic interruption after dispatch admission",
        ):
            await harness.worker.run_once()

    after_interruption = await count_active_dispatch_receipts(
        harness,
        document,
    )

    await harness.expire_lease(document.id)

    after_expiry = await count_active_dispatch_receipts(
        harness,
        document,
    )

    await invalidate_summary_dispatch(
        harness,
        document,
        "delete_account",
    )

    after_erasure = await count_active_dispatch_receipts(
        harness,
        document,
    )

    assert observations == [1]
    assert after_interruption == 1
    assert after_expiry == 1
    assert after_erasure == 1


@pytest.mark.parametrize("failure", ["invalid_schema", "transport_error"])
async def test_durable_dispatch_receipt_retry_isolation(harness, monkeypatch, failure):
    document = await harness.upload()
    counts = []

    async def respond(request: httpx.Request) -> httpx.Response:
        counts.append(await count_active_dispatch_receipts(harness, document))
        if len(counts) == 1:
            if failure == "transport_error":
                raise httpx.ReadError("Synthetic uncertain request", request=request)
            return httpx.Response(200, json={"choices": [{"message": {"content": "invalid"}}]})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": READY.summary.model_dump_json()}}]}
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )
    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))
        monkeypatch.setattr(harness.worker, "_generator", generator)
        assert await harness.worker.run_once() == "ready"
    # An invalid schema still had a known response. A transport error is
    # uncertain; completion of its retry must not settle the old receipt.
    assert counts == ([1, 1] if failure == "invalid_schema" else [1, 2])
    assert await count_active_dispatch_receipts(harness, document) == (
        0 if failure == "invalid_schema" else 1
    )


async def test_durable_dispatch_receipt_bound_to_exact_claim(harness):
    from dataclasses import replace
    from uuid import uuid4

    document = await harness.upload()
    claim = await harness.claim()
    assert claim is not None
    first_id, second_id = uuid4(), uuid4()
    async with harness.summary_transactions() as repository:
        assert await repository.record_dispatch(claim, first_id)
        assert await repository.record_dispatch(claim, second_id)
    assert await count_active_dispatch_receipts(harness, document) == 2
    assert await harness.service.delete(harness.user_id)
    async with harness.summary_transactions() as repository:
        assert not await repository.record_dispatch(claim, uuid4())
        assert not await repository.settle_dispatch(replace(claim, token=uuid4()), first_id)
        assert await repository.settle_dispatch(claim, second_id)
        assert not await repository.settle_dispatch(claim, second_id)
    assert await count_active_dispatch_receipts(harness, document) == 1
    async with harness.summary_transactions() as repository:
        assert await repository.settle_dispatch(claim, first_id)
    assert await count_active_dispatch_receipts(harness, document) == 0


async def test_durable_dispatch_receipt_admission_rolls_back(harness):
    from uuid import uuid4

    document = await harness.upload()
    claim = await harness.claim()
    assert claim is not None
    with pytest.raises(RuntimeError, match="Synthetic rollback"):
        async with harness.summary_transactions() as repository:
            assert await repository.record_dispatch(claim, uuid4())
            raise RuntimeError("Synthetic rollback")
    assert await count_active_dispatch_receipts(harness, document) == 0


async def test_durable_dispatch_receipt_timeout_is_unresolved(harness, monkeypatch):
    document = await harness.upload()
    counts = []

    async def respond(request: httpx.Request) -> httpx.Response:
        counts.append(await count_active_dispatch_receipts(harness, document))
        raise httpx.ReadTimeout("Synthetic uncertain request", request=request)

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )
    async with backend.client:
        generator = CvSummaryService(LLMGateway(backend, max_retries=1))
        monkeypatch.setattr(harness.worker, "_generator", generator)
        assert await harness.worker.run_once() == "retry_scheduled"
    assert counts == [1]
    assert await count_active_dispatch_receipts(harness, document) == 1


async def test_durable_dispatch_receipt_blocks_downgrade(harness, database_url):
    from uuid import uuid4

    document = await harness.upload()
    claim = await harness.claim()
    assert claim is not None
    async with harness.summary_transactions() as repository:
        assert await repository.record_dispatch(claim, uuid4())
    await invalidate_summary_dispatch(harness, document, "delete_account")
    # The original summary row and its retry history are gone; the receipt
    # independently prevents the migration from discarding uncertain work.
    result = psql(
        database_url.database,
        "--single-transaction",
        "-f",
        "-",
        sql_input=SUMMARY_DOWN.read_text(encoding="utf-8"),
        check=False,
    )
    assert result.returncode != 0
    assert "dispatch receipts remain" in result.stderr
    assert await count_active_dispatch_receipts(harness, document) == 1


async def test_erasure_obligations_wait_for_file_and_dispatch_completion(harness):
    from uuid import uuid4

    from app.profiles.cv_cleanup import CvCleanupWorker
    from app.profiles.cv_erasure import read_cv_erasure_obligations

    document = await harness.upload()
    claim = await harness.claim()
    assert claim is not None
    dispatch_id = uuid4()
    async with harness.summary_transactions() as repository:
        assert await repository.record_dispatch(claim, dispatch_id)

    async def snapshot():
        async with harness.sessions.begin() as session:
            return await read_cv_erasure_obligations(session, harness.user_id)

    before = await snapshot()
    assert before.account_present
    assert before.current_documents == 1
    assert before.outstanding_files == 0
    assert before.unresolved_dispatches == 1
    assert not before.tracked_obligations_clear

    await invalidate_summary_dispatch(harness, document, "delete_account")
    deleted = await snapshot()
    assert not deleted.account_present
    assert deleted.current_documents == 0
    assert deleted.outstanding_files == 1
    assert deleted.exhausted_files == 0
    assert deleted.unresolved_dispatches == 1
    assert not deleted.tracked_obligations_clear

    cleanup = CvCleanupWorker(
        transactions=harness.transactions, storage=harness.storage, retry_delay=RETRY_DELAY
    )
    assert await cleanup.run_once() == "deleted"
    after_file = await snapshot()
    assert after_file.outstanding_files == 0
    assert after_file.unresolved_dispatches == 1
    assert not after_file.tracked_obligations_clear

    async with harness.summary_transactions() as repository:
        assert await repository.settle_dispatch(claim, dispatch_id)
    after_dispatch = await snapshot()
    assert after_dispatch.unresolved_dispatches == 0
    assert after_dispatch.tracked_obligations_clear


async def test_erasure_obligations_isolate_owner_and_retain_exhausted_cleanup(harness, new_student):
    from app.profiles.cv_erasure import read_cv_erasure_obligations

    other = await new_student()
    other_document = await harness.service.upload(other, content=PDF, consent=harness.consent)
    document = await harness.upload()
    await harness.upload()
    await harness.execute(
        "UPDATE cv_file_intents SET failed_attempts = 4 WHERE storage_key = :key",
        key=document.storage_key,
    )
    await invalidate_summary_dispatch(harness, document, "delete_account")
    async with harness.sessions.begin() as session:
        own = await read_cv_erasure_obligations(session, harness.user_id)
        unrelated = await read_cv_erasure_obligations(session, other)
    assert not own.account_present
    assert own.current_documents == 0
    assert own.outstanding_files == 2
    assert own.exhausted_files == 1
    assert own.unresolved_dispatches == 0
    assert not own.tracked_obligations_clear
    assert unrelated.account_present
    assert unrelated.current_documents == 1
    assert unrelated.outstanding_files == 0
    assert unrelated.exhausted_files == 0
    assert unrelated.unresolved_dispatches == 0
    assert not unrelated.tracked_obligations_clear
    assert harness.storage.read(other_document.storage_key) == PDF
