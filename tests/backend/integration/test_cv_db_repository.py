"""PostgreSQL CV repository and transactional lifecycle tests."""

import asyncio
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import URL, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from test_cv_persistence import BASELINE, CV_UP, MIGRATIONS
from test_database_baseline import psql

from app.profiles.cv_cleanup import CvCleanupWorker
from app.profiles.cv_consent import (
    CvConsentPolicy,
    CvConsentReceipt,
    CvConsentRequest,
)
from app.profiles.cv_db_repository import (
    SqlCvRepository,
    create_cv_transactions,
)
from app.profiles.cv_models import create_cv_document
from app.profiles.cv_repository import (
    MAX_CLEANUP_ATTEMPTS,
    CvFileIntent,
)
from app.profiles.cv_service import CvDocumentService
from app.profiles.cv_storage import LocalPrivateCvStorage
from app.profiles.service import ProfileAccessDenied

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with Compose running",
)

REPO_ROOT = Path(__file__).resolve().parents[3]

UPLOAD_WINDOW = timedelta(minutes=5)
RETRY_DELAY = timedelta(minutes=1)

PDF = b"%PDF-1.7 synthetic private document"


def utc_now():
    return datetime.now(UTC)


@pytest.fixture
def database_url():
    """Create and initialize a disposable PostgreSQL database."""

    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    config = json.loads(result.stdout)["services"]["db"]

    environment = config["environment"]

    port = next(item["published"] for item in config["ports"] if item["target"] == 5432)

    name = f"synapseitu_test_{uuid4().hex}"

    url = URL.create(
        drivername="postgresql+asyncpg",
        username=environment["POSTGRES_USER"],
        password=environment["POSTGRES_PASSWORD"],
        host="127.0.0.1",
        port=int(port),
        database=name,
    )

    psql(
        "postgres",
        "-c",
        f"CREATE DATABASE {name} TEMPLATE template0",
    )

    try:
        # The profile runtime reads every section, the languages column included.
        for script in (BASELINE, CV_UP, MIGRATIONS / "profile_languages.up.sql"):
            psql(
                name,
                "--single-transaction",
                "-f",
                "-",
                sql_input=script.read_text(encoding="utf-8"),
            )

        yield url

    finally:
        psql(
            "postgres",
            "-c",
            f"DROP DATABASE {name} WITH (FORCE)",
        )


@pytest.fixture
async def sessions(database_url):
    engine = create_async_engine(
        database_url,
        isolation_level="READ COMMITTED",
    )

    try:
        yield async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

    finally:
        await engine.dispose()


@pytest.fixture
def transactions(sessions):
    return create_cv_transactions(sessions)


@pytest.fixture
async def new_student(sessions):
    async def create(
        *,
        role="student",
        verified=True,
        suspended=False,
    ):
        user_id = uuid4()

        async with sessions.begin() as session:
            await session.execute(
                text(
                    """
                    INSERT INTO users (
                        id,
                        email,
                        name,
                        password_hash,
                        role,
                        verified_at,
                        suspended_at
                    )
                    VALUES (
                        :id,
                        :email,
                        'Synthetic Student',
                        'fixture-hash',
                        :role,
                        :verified_at,
                        :suspended_at
                    )
                    """
                ),
                {
                    "id": user_id,
                    "email": f"{user_id.hex}@example.test",
                    "role": role,
                    "verified_at": utc_now() if verified else None,
                    "suspended_at": utc_now() if suspended else None,
                },
            )

        return user_id

    return create


def make_document(user_id):
    now = utc_now()

    consent = CvConsentReceipt(
        consent_version="a" * 64,
        consented_at=now,
    )

    return create_cv_document(
        user_id=user_id,
        size_bytes=len(PDF),
        consent=consent,
        now=now,
    )


async def reserve_document(
    transactions,
    document,
    *,
    due_at=None,
):
    intent = CvFileIntent(
        storage_key=document.storage_key,
        owner_id=document.user_id,
        purpose="staged_upload",
        due_at=due_at or utc_now() + UPLOAD_WINDOW,
    )

    async with transactions() as repository:
        assert await repository.lock_student(
            document.user_id,
        )

        await repository.reserve_upload(intent)

    return intent


async def activate_document(
    transactions,
    document,
):
    async with transactions() as repository:
        await repository.activate_upload(
            document,
            now=utc_now(),
        )


async def create_current(
    transactions,
    user_id,
):
    document = make_document(user_id)

    await reserve_document(
        transactions,
        document,
    )

    await activate_document(
        transactions,
        document,
    )

    return document


async def scalar(
    sessions,
    statement,
    **parameters,
):
    async with sessions.begin() as session:
        result = await session.execute(
            text(statement),
            parameters,
        )

        return result.scalar_one()


async def get_current(
    transactions,
    user_id,
):
    async with transactions() as repository:
        return await repository.get_current(user_id)


async def get_intent(
    transactions,
    storage_key,
):
    async with transactions() as repository:
        return await repository.lock_file_intent(
            storage_key,
        )


async def test_repository_requires_active_transaction(
    sessions,
):
    async with sessions() as session:
        repository = SqlCvRepository(session)

        with pytest.raises(
            RuntimeError,
            match="active transaction",
        ):
            await repository.get_current(uuid4())


@pytest.mark.parametrize(
    "state",
    [
        "missing",
        "unverified",
        "suspended",
        "owner",
    ],
)
async def test_invalid_accounts_cannot_activate_cv(
    transactions,
    new_student,
    state,
):
    if state == "missing":
        user_id = uuid4()

    else:
        user_id = await new_student(
            verified=state != "unverified",
            suspended=state == "suspended",
            role="owner" if state == "owner" else "student",
        )

    document = make_document(user_id)

    async with transactions() as repository:
        assert not await repository.lock_student(user_id)

        with pytest.raises(ProfileAccessDenied):
            await repository.activate_upload(
                document,
                now=utc_now(),
            )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        is None
    )


async def test_activation_creates_profile_and_pending_summary(
    sessions,
    transactions,
    new_student,
):
    user_id = await new_student()

    document = await create_current(
        transactions,
        user_id,
    )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        == document
    )

    assert (
        await scalar(
            sessions,
            "SELECT count(*) FROM student_profiles WHERE user_id = :id",
            id=user_id,
        )
        == 1
    )

    assert (
        await scalar(
            sessions,
            """
            SELECT count(*)
            FROM cv_summaries
            WHERE cv_document_id = :id
              AND status = 'pending'
              AND summary IS NULL
            """,
            id=document.id,
        )
        == 1
    )

    assert (
        await get_intent(
            transactions,
            document.storage_key,
        )
        is None
    )


async def test_replacement_preserves_structured_profile(
    sessions,
    transactions,
    new_student,
):
    user_id = await new_student()

    original = await create_current(
        transactions,
        user_id,
    )

    async with sessions.begin() as session:
        await session.execute(
            text(
                """
                UPDATE student_profiles
                SET skills = '["Python"]'::jsonb
                WHERE user_id = :id
                """
            ),
            {"id": user_id},
        )

        await session.execute(
            text(
                """
                UPDATE cv_summaries
                SET status = 'ready',
                    summary = '{"skills":["Python"],"interests":[]}'::jsonb
                WHERE cv_document_id = :id
                """
            ),
            {"id": original.id},
        )

    replacement = await create_current(
        transactions,
        user_id,
    )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        == replacement
    )

    assert (
        await scalar(
            sessions,
            """
            SELECT skills ->> 0
            FROM student_profiles
            WHERE user_id = :id
            """,
            id=user_id,
        )
        == "Python"
    )

    assert (
        await scalar(
            sessions,
            """
            SELECT count(*)
            FROM cv_summaries
            WHERE cv_document_id = :id
            """,
            id=original.id,
        )
        == 0
    )

    assert (
        await scalar(
            sessions,
            """
            SELECT status
            FROM cv_summaries
            WHERE cv_document_id = :id
            """,
            id=replacement.id,
        )
        == "pending"
    )

    retired = await get_intent(
        transactions,
        original.storage_key,
    )

    assert retired.purpose == "retired_document"
    assert retired.failed_attempts == 0


async def test_activation_rollback_restores_previous_document(
    sessions,
    transactions,
    new_student,
):
    user_id = await new_student()

    original = await create_current(
        transactions,
        user_id,
    )

    replacement = make_document(user_id)

    reservation = await reserve_document(
        transactions,
        replacement,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated transaction failure",
    ):
        async with transactions() as repository:
            await repository.activate_upload(
                replacement,
                now=utc_now(),
            )

            raise RuntimeError("Simulated transaction failure.")

    assert (
        await get_current(
            transactions,
            user_id,
        )
        == original
    )

    assert (
        await get_intent(
            transactions,
            original.storage_key,
        )
        is None
    )

    assert (
        await get_intent(
            transactions,
            replacement.storage_key,
        )
        == reservation
    )

    assert (
        await scalar(
            sessions,
            """
            SELECT count(*)
            FROM cv_summaries
            WHERE cv_document_id = :id
            """,
            id=original.id,
        )
        == 1
    )

    assert (
        await scalar(
            sessions,
            """
            SELECT count(*)
            FROM cv_summaries
            WHERE cv_document_id = :id
            """,
            id=replacement.id,
        )
        == 0
    )


async def test_duplicate_upload_reservation_is_rejected(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = make_document(user_id)

    original = await reserve_document(
        transactions,
        document,
    )

    with pytest.raises(IntegrityError):
        async with transactions() as repository:
            await repository.reserve_upload(original)

    assert (
        await get_intent(
            transactions,
            document.storage_key,
        )
        == original
    )


@pytest.mark.parametrize(
    ("purpose", "attempts"),
    [
        ("retired_document", 0),
        ("staged_upload", 1),
    ],
)
async def test_reservation_requires_fresh_staged_intent(
    transactions,
    purpose,
    attempts,
):
    intent = CvFileIntent(
        storage_key=uuid4(),
        owner_id=uuid4(),
        purpose=purpose,
        due_at=utc_now() + UPLOAD_WINDOW,
        failed_attempts=attempts,
    )

    async with transactions() as repository:
        with pytest.raises(
            ValueError,
            match="fresh staged intent",
        ):
            await repository.reserve_upload(intent)

    assert (
        await get_intent(
            transactions,
            intent.storage_key,
        )
        is None
    )


async def test_active_storage_key_cannot_be_reserved(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = await create_current(
        transactions,
        user_id,
    )

    intent = CvFileIntent(
        storage_key=document.storage_key,
        owner_id=document.user_id,
        purpose="staged_upload",
        due_at=utc_now() + UPLOAD_WINDOW,
    )

    async with transactions() as repository:
        with pytest.raises(
            ValueError,
            match="active CV",
        ):
            await repository.reserve_upload(intent)

    assert (
        await get_current(
            transactions,
            user_id,
        )
        == document
    )


async def test_expired_reservation_cannot_be_activated(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = make_document(user_id)

    await reserve_document(
        transactions,
        document,
        due_at=utc_now() - timedelta(seconds=1),
    )

    with pytest.raises(
        ValueError,
        match="ineligible",
    ):
        await activate_document(
            transactions,
            document,
        )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        is None
    )

    intent = await get_intent(
        transactions,
        document.storage_key,
    )

    assert intent.eligible_for_cleanup(utc_now())


async def test_missing_reservation_cannot_be_activated(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = make_document(user_id)

    with pytest.raises(
        ValueError,
        match="missing or ineligible",
    ):
        await activate_document(
            transactions,
            document,
        )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        is None
    )


async def test_delete_current_is_idempotent(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = await create_current(
        transactions,
        user_id,
    )

    async with transactions() as repository:
        assert await repository.delete_current(
            user_id,
            now=await repository.current_time(),
        )

    async with transactions() as repository:
        assert not await repository.delete_current(
            user_id,
            now=await repository.current_time(),
        )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        is None
    )

    retired = await get_intent(
        transactions,
        document.storage_key,
    )

    assert retired.purpose == "retired_document"


async def test_account_deletion_preserves_recovery_record(
    sessions,
    transactions,
    new_student,
):
    user_id = await new_student()

    document = await create_current(
        transactions,
        user_id,
    )

    async with sessions.begin() as session:
        await session.execute(
            text("DELETE FROM users WHERE id = :id"),
            {"id": user_id},
        )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        is None
    )

    async with transactions() as repository:
        # Retirement timestamps are generated by PostgreSQL.
        # Use the same authoritative clock when claiming cleanup.
        intent = await repository.claim_due_cleanup(
            now=await repository.current_time(),
        )

        assert intent is not None
        assert intent.storage_key == document.storage_key
        assert intent.purpose == "retired_document"


async def test_concurrent_cleanup_workers_skip_locked_records(
    transactions,
    new_student,
):
    user_id = await new_student()

    first = make_document(user_id)
    second = make_document(user_id)

    await reserve_document(
        transactions,
        first,
        due_at=utc_now() - timedelta(minutes=2),
    )

    await reserve_document(
        transactions,
        second,
        due_at=utc_now() - timedelta(minutes=1),
    )

    async with transactions() as first_worker:
        first_claim = await first_worker.claim_due_cleanup(
            now=utc_now(),
        )

        assert first_claim.storage_key == first.storage_key

        async with transactions() as second_worker:
            second_claim = await asyncio.wait_for(
                second_worker.claim_due_cleanup(
                    now=utc_now(),
                ),
                timeout=5,
            )

            assert second_claim.storage_key == second.storage_key

            async with transactions() as third_worker:
                third_claim = await asyncio.wait_for(
                    third_worker.claim_due_cleanup(
                        now=utc_now(),
                    ),
                    timeout=5,
                )

                assert third_claim is None


async def test_cleanup_skips_upload_locked_intent(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = make_document(user_id)

    reservation = await reserve_document(
        transactions,
        document,
        due_at=utc_now() - timedelta(seconds=1),
    )

    async with transactions() as uploader:
        assert await uploader.lock_student(user_id)

        assert (
            await uploader.lock_file_intent(
                document.storage_key,
            )
            == reservation
        )

        async with transactions() as worker:
            claim = await asyncio.wait_for(
                worker.claim_due_cleanup(
                    now=utc_now(),
                ),
                timeout=5,
            )

            assert claim is None

    async with transactions() as worker:
        assert (
            await worker.claim_due_cleanup(
                now=utc_now(),
            )
            == reservation
        )


async def test_cleanup_never_claims_active_storage_key(
    sessions,
    transactions,
    new_student,
):
    user_id = await new_student()

    document = await create_current(
        transactions,
        user_id,
    )

    # Inject inconsistent metadata directly to verify that
    # cleanup still refuses to claim an active document.
    async with sessions.begin() as session:
        await session.execute(
            text(
                """
                INSERT INTO cv_file_intents (
                    storage_key,
                    owner_id,
                    purpose,
                    due_at
                )
                VALUES (
                    :key,
                    :owner,
                    'retired_document',
                    :due_at
                )
                """
            ),
            {
                "key": document.storage_key,
                "owner": document.user_id,
                "due_at": utc_now() - timedelta(seconds=1),
            },
        )

    async with transactions() as repository:
        assert (
            await repository.claim_due_cleanup(
                now=utc_now(),
            )
            is None
        )

    assert (
        await get_current(
            transactions,
            user_id,
        )
        == document
    )


async def test_cleanup_failure_transition_is_validated(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = make_document(user_id)

    original = await reserve_document(
        transactions,
        document,
        due_at=utc_now() - timedelta(seconds=1),
    )

    async with transactions() as repository:
        claimed = await repository.claim_due_cleanup(
            now=utc_now(),
        )

        assert claimed == original

        with pytest.raises(
            ValueError,
            match="Invalid cleanup failure",
        ):
            await repository.save_cleanup_failure(
                original,
            )

        updated = original.after_failure(
            now=utc_now(),
            retry_delay=RETRY_DELAY,
        )

        await repository.save_cleanup_failure(updated)

    assert (
        await get_intent(
            transactions,
            document.storage_key,
        )
        == updated
    )

    assert not updated.can_activate(utc_now())

    async with transactions() as repository:
        assert (
            await repository.claim_due_cleanup(
                now=utc_now(),
            )
            is None
        )

        with pytest.raises(
            ValueError,
            match="ineligible",
        ):
            await repository.activate_upload(
                document,
                now=utc_now(),
            )


async def test_cleanup_requires_claim_in_current_transaction(
    transactions,
    new_student,
):
    user_id = await new_student()

    document = make_document(user_id)

    await reserve_document(
        transactions,
        document,
        due_at=utc_now() - timedelta(seconds=1),
    )

    async with transactions() as repository:
        assert (
            await repository.claim_due_cleanup(
                now=utc_now(),
            )
            is not None
        )

    async with transactions() as repository:
        with pytest.raises(
            RuntimeError,
            match="locked recovery claim",
        ):
            await repository.complete_cleanup(
                document.storage_key,
            )

    assert (
        await get_intent(
            transactions,
            document.storage_key,
        )
        is not None
    )


async def test_cleanup_ignores_exhausted_records(
    sessions,
    transactions,
):
    storage_key = uuid4()

    async with sessions.begin() as session:
        await session.execute(
            text(
                """
                INSERT INTO cv_file_intents (
                    storage_key,
                    owner_id,
                    purpose,
                    due_at,
                    failed_attempts
                )
                VALUES (
                    :key,
                    :owner,
                    'retired_document',
                    :due_at,
                    :attempts
                )
                """
            ),
            {
                "key": storage_key,
                "owner": uuid4(),
                "due_at": utc_now() - timedelta(days=1),
                "attempts": MAX_CLEANUP_ATTEMPTS,
            },
        )

    async with transactions() as repository:
        assert (
            await repository.claim_due_cleanup(
                now=utc_now(),
            )
            is None
        )

    intent = await get_intent(
        transactions,
        storage_key,
    )

    assert intent.exhausted


class SyntheticExtractor:
    """Avoid repeating PDF parser tests in repository integration."""

    def extract(self, content):
        assert content == PDF

        return "Skills: Python\nInterests: computer engineering"


async def test_real_storage_lifecycle_and_cleanup(
    transactions,
    new_student,
    tmp_path,
):
    user_id = await new_student()

    storage = LocalPrivateCvStorage(
        tmp_path / "private-cvs",
    )

    policy = CvConsentPolicy(
        revision="integration-test-v1",
        external_services=(),
    )

    consent = CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    # No explicit clock is injected. Both services use the
    # authoritative PostgreSQL clock through the repository.
    service = CvDocumentService(
        transactions=transactions,
        storage=storage,
        extractor=SyntheticExtractor(),
        consent_policy=policy,
        upload_window=UPLOAD_WINDOW,
    )

    worker = CvCleanupWorker(
        transactions=transactions,
        storage=storage,
        retry_delay=RETRY_DELAY,
    )

    original = await service.upload(
        user_id,
        content=PDF,
        consent=consent,
    )

    assert storage.read(original.storage_key) == PDF

    replacement = await service.upload(
        user_id,
        content=PDF,
        consent=consent,
    )

    assert await service.get(user_id) == replacement

    assert storage.read(original.storage_key) == PDF
    assert storage.read(replacement.storage_key) == PDF

    # Cleanup must succeed immediately after committed replacement.
    # Do not add sleeps or relax this assertion.
    assert await worker.run_once() == "deleted"

    with pytest.raises(FileNotFoundError):
        storage.read(original.storage_key)

    assert storage.read(replacement.storage_key) == PDF

    assert await service.delete(user_id)

    assert await service.get(user_id) is None

    assert await worker.run_once() == "deleted"

    with pytest.raises(FileNotFoundError):
        storage.read(replacement.storage_key)

    assert await worker.run_once() == "idle"

    assert (
        await get_intent(
            transactions,
            original.storage_key,
        )
        is None
    )

    assert (
        await get_intent(
            transactions,
            replacement.storage_key,
        )
        is None
    )


async def test_concurrent_replacements_leave_one_current_cv(
    sessions,
    transactions,
    new_student,
):
    user_id = await new_student()

    original = await create_current(
        transactions,
        user_id,
    )

    first = make_document(user_id)
    second = make_document(user_id)

    await reserve_document(transactions, first)
    await reserve_document(transactions, second)

    await asyncio.wait_for(
        asyncio.gather(
            activate_document(transactions, first),
            activate_document(transactions, second),
        ),
        timeout=10,
    )

    current = await get_current(
        transactions,
        user_id,
    )

    assert current in (first, second)

    retired = second if current == first else first

    assert (
        await scalar(
            sessions,
            """
            SELECT count(*)
            FROM cv_documents
            WHERE user_id = :id
            """,
            id=user_id,
        )
        == 1
    )

    assert (
        await scalar(
            sessions,
            "SELECT count(*) FROM cv_summaries",
        )
        == 1
    )

    for document in (original, retired):
        intent = await get_intent(
            transactions,
            document.storage_key,
        )

        assert intent.purpose == "retired_document"

    assert (
        await get_intent(
            transactions,
            current.storage_key,
        )
        is None
    )


async def test_repository_clock_uses_postgres_time(
    sessions,
):
    """The repository clock must come from PostgreSQL."""

    async with sessions.begin() as session:
        repository = SqlCvRepository(session)

        before = (
            await session.execute(
                text("SELECT clock_timestamp()"),
            )
        ).scalar_one()

        current = await repository.current_time()

        after = (
            await session.execute(
                text("SELECT clock_timestamp()"),
            )
        ).scalar_one()

        assert current.utcoffset() == timedelta(0)

        assert before <= current <= after


async def test_cleanup_correlation_survives_account_deletion(
    sessions,
    transactions,
    new_student,
    tmp_path,
    monkeypatch,
):
    owner = await new_student()
    unrelated_owner = await new_student()

    storage = LocalPrivateCvStorage(
        tmp_path / "private-cvs",
    )

    policy = CvConsentPolicy(
        revision="cleanup-correlation-v1",
        external_services=(),
    )

    consent = CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    service = CvDocumentService(
        transactions=transactions,
        storage=storage,
        extractor=SyntheticExtractor(),
        consent_policy=policy,
        upload_window=UPLOAD_WINDOW,
    )

    async def upload_for(user_id):
        return await service.upload(
            user_id,
            content=PDF,
            consent=consent,
        )

    # Create both an older retired CV and a current CV.
    retired = await upload_for(owner)
    current = await upload_for(owner)

    # Create unrelated recovery work to verify isolation.
    unrelated_retired = await upload_for(unrelated_owner)
    unrelated_current = await upload_for(unrelated_owner)

    # Simulate interruption after writing an upload's file,
    # but before activating its document metadata.
    original_store = storage.store
    abandoned_keys = []

    def fail_after_store(key, content):
        original_store(key, content)
        abandoned_keys.append(key)

        raise OSError("Synthetic interrupted upload")

    monkeypatch.setattr(
        storage,
        "store",
        fail_after_store,
    )

    with pytest.raises(
        OSError,
        match="Synthetic interrupted upload",
    ):
        await upload_for(owner)

    assert len(abandoned_keys) == 1

    abandoned_key = abandoned_keys[0]

    assert (
        await get_current(
            transactions,
            owner,
        )
        == current
    )

    # Account deletion must preserve correlation for all
    # outstanding private files, not just the latest CV.
    async with sessions.begin() as session:
        await session.execute(
            text("DELETE FROM users WHERE id = :id"),
            {"id": owner},
        )

    # JSON projection deliberately avoids referencing a
    # nonexistent SQL column during the RED phase.
    correlated_keys = await scalar(
        sessions,
        """
        SELECT ARRAY(
            SELECT storage_key
            FROM cv_file_intents AS intent
            WHERE to_jsonb(intent) ->> 'owner_id' = :owner
            ORDER BY storage_key
        )
        """,
        owner=str(owner),
    )

    assert set(correlated_keys) == {
        retired.storage_key,
        current.storage_key,
        abandoned_key,
    }

    assert unrelated_retired.storage_key not in correlated_keys

    assert (
        await get_current(
            transactions,
            unrelated_owner,
        )
        == unrelated_current
    )

    assert (
        await get_current(
            transactions,
            owner,
        )
        is None
    )


async def test_upload_reservation_cannot_be_activated_by_another_owner(
    transactions,
    new_student,
):
    original_owner = await new_student()
    different_owner = await new_student()

    document = make_document(original_owner)

    reservation = await reserve_document(
        transactions,
        document,
    )

    # Keep the document and storage identities unchanged,
    # but simulate an incorrect internal owner association.
    mismatched_document = document.model_copy(
        update={"user_id": different_owner},
    )

    with pytest.raises(
        ValueError,
        match="owner",
    ):
        await activate_document(
            transactions,
            mismatched_document,
        )

    assert (
        await get_current(
            transactions,
            original_owner,
        )
        is None
    )

    assert (
        await get_current(
            transactions,
            different_owner,
        )
        is None
    )

    assert (
        await get_intent(
            transactions,
            document.storage_key,
        )
        == reservation
    )


async def test_cleanup_failure_cannot_change_owner(transactions, new_student):
    owner = await new_student()
    document = make_document(owner)
    original = await reserve_document(
        transactions, document, due_at=utc_now() - timedelta(seconds=1)
    )
    async with transactions() as repository:
        claimed = await repository.claim_due_cleanup(now=utc_now())
        assert claimed == original
        updated = original.after_failure(now=utc_now(), retry_delay=RETRY_DELAY)
        forged = updated.model_copy(update={"owner_id": uuid4()})
        with pytest.raises(ValueError, match="Invalid cleanup failure"):
            await repository.save_cleanup_failure(forged)
        await repository.save_cleanup_failure(updated)
    assert (await get_intent(transactions, document.storage_key)).owner_id == owner


@pytest.mark.parametrize("suspended", [False, True])
async def test_reservation_requires_live_eligible_owner(
    sessions, transactions, new_student, suspended
):
    owner = await new_student(suspended=suspended)
    if not suspended:
        async with sessions.begin() as session:
            await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": owner})
    document = make_document(owner)
    intent = CvFileIntent(
        storage_key=document.storage_key,
        owner_id=owner,
        purpose="staged_upload",
        due_at=utc_now() + UPLOAD_WINDOW,
    )
    with pytest.raises(ProfileAccessDenied):
        async with transactions() as repository:
            await repository.reserve_upload(intent)
    assert await get_intent(transactions, document.storage_key) is None


@pytest.mark.parametrize("replace_root", [False, True])
async def test_cleanup_retains_recovery_when_storage_unavailable(
    sessions, transactions, new_student, tmp_path, replace_root
):
    owner = await new_student()
    root = tmp_path / "private-cvs"
    storage = LocalPrivateCvStorage(root)
    document = await create_current(transactions, owner)
    storage.store(document.storage_key, PDF)
    async with transactions() as repository:
        assert await repository.delete_current(owner, now=await repository.current_time())
    original_root = tmp_path / "disconnected-private-cvs"
    root.rename(original_root)
    if replace_root:
        root.mkdir()
    worker = CvCleanupWorker(transactions=transactions, storage=storage, retry_delay=RETRY_DELAY)
    assert await worker.run_once() == "retry_scheduled"
    intent = await get_intent(transactions, document.storage_key)
    assert intent.owner_id == owner
    assert intent.failed_attempts == 1
    assert (original_root / f"{document.storage_key.hex}.pdf").read_bytes() == PDF
    if replace_root:
        root.rmdir()
    original_root.rename(root)
    async with sessions.begin() as session:
        await session.execute(
            text("""
                UPDATE cv_file_intents
                SET due_at = clock_timestamp() - interval '1 second'
                WHERE storage_key = :key
            """),
            {"key": document.storage_key},
        )
    assert await worker.run_once() == "deleted"
    assert await get_intent(transactions, document.storage_key) is None
    assert not (root / f"{document.storage_key.hex}.pdf").exists()
