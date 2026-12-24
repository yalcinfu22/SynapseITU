"""Assembled private profile runtime integration tests.

Use real PostgreSQL, private filesystem storage and FastAPI lifespan.

Only teammate-owned authentication, rewards, administration and
AI generation are replaced with explicit synthetic test adapters.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from test_cv_db_repository import PDF, SyntheticExtractor
from test_cv_db_repository import database_url as database_url
from test_cv_db_repository import new_student as new_student
from test_cv_db_repository import sessions as sessions
from test_cv_summary_integration import Generator, Switches
from test_cv_summary_integration import summary_schema as summary_schema

from app.admin.service import SettingsReader
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_storage import STORAGE_ID_FILENAME
from app.profiles.runtime import open_profile_runtime
from app.profiles.runtime_config import (
    ProfileRuntimeConfig,
    ProfileRuntimeConfigError,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("SYNAPSEITU_TEST_POSTGRES") != "1",
    reason="Set SYNAPSEITU_TEST_POSTGRES=1 with Compose running",
)

PROFILE_URL = "/profiles/me"
CV_URL = "/profiles/me/cv"
CONSENT_URL = f"{CV_URL}/consent"
SUMMARY_URL = f"{CV_URL}/summary"

QUALIFYING_PROFILE = {
    "education": [
        {
            "institution": "Synthetic University",
            "degree_level": "bachelor_student",
            "field": "Computer Engineering",
            "start_date": "2024-09-01",
        },
    ],
    "skills": ["Python"],
    "projects": [
        {
            "title": "Synthetic project",
            "description": "A PostgreSQL application",
        },
    ],
    "interests": [
        "Software engineering",
    ],
}


@pytest.fixture
def runtime_config(
    database_url,
    summary_schema,
    tmp_path,
):
    root = tmp_path / "private-cvs"
    root.mkdir(mode=0o700)
    storage_id = uuid4()
    (root / STORAGE_ID_FILENAME).write_bytes(str(storage_id).encode("ascii"))
    return ProfileRuntimeConfig(
        database_url=database_url,
        storage_root=root,
        storage_id=storage_id,
        consent_policy=CvConsentPolicy(
            revision="runtime-integration-v1",
            external_services=(),
        ),
        max_uploads=1,
        max_pdf_extractions=1,
    )


def build_test_app(
    config,
    user_id,
    *,
    reward_factory=None,
    switches=None,
    generator=None,
    run_workers=False,
):
    application = create_app(
        profile_config=config,
        profile_reward_factory=reward_factory,
        cv_switches=switches,
        cv_generator=generator,
        cv_extractor=SyntheticExtractor(),
        run_profile_workers=run_workers,
    )

    async def authenticate_student():
        return CurrentUser(
            id=user_id,
            role="student",
            verified=True,
        )

    application.dependency_overrides[authenticate] = authenticate_student

    return application


@asynccontextmanager
async def running_client(
    application,
) -> AsyncIterator[httpx.AsyncClient]:
    """ASGITransport does not automatically run lifespan events."""

    async with application.router.lifespan_context(
        application,
    ):
        transport = httpx.ASGITransport(
            app=application,
        )

        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            yield client


async def upload_cv(
    client,
    policy,
):
    return await client.post(
        CV_URL,
        files={
            "file": (
                "synthetic-cv.pdf",
                PDF,
                "application/pdf",
            ),
        },
        data={
            "accepted": "true",
            "consent_version": policy.version,
        },
    )


def stored_files(
    root: Path,
):
    return list(
        root.glob("*.pdf"),
    )


async def test_configured_cv_runtime_connects_all_endpoints(
    runtime_config,
    new_student,
):
    user_id = await new_student()

    switches = Switches()

    generator = Generator()

    application = build_test_app(
        runtime_config,
        user_id,
        switches=switches,
        generator=generator,
    )

    assert application.state.profile_runtime is None

    async with running_client(application) as client:
        runtime = application.state.profile_runtime

        assert runtime is not None

        health = await client.get("/health")

        assert health.status_code == 200

        disclosure = await client.get(
            CONSENT_URL,
        )

        assert disclosure.status_code == 200

        assert disclosure.json() == {
            "consent_version": (runtime_config.consent_policy.version),
            "external_services": [],
        }

        missing = await client.get(CV_URL)

        assert missing.status_code == 404

        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert response.status_code == 201

        uploaded = response.json()

        assert "storage_key" not in uploaded

        assert "user_id" not in uploaded

        metadata = await client.get(CV_URL)

        assert metadata.status_code == 200

        assert metadata.json() == uploaded

        assert len(stored_files(runtime_config.storage_root)) == 1

        pending = await client.get(
            SUMMARY_URL,
        )

        assert pending.status_code == 200

        assert pending.json() == {
            "status": "pending",
            "summary": None,
        }

        assert runtime.summary_worker is not None

        assert await runtime.summary_worker.run_once() == ("ready")

        ready = await client.get(
            SUMMARY_URL,
        )

        assert ready.status_code == 200

        assert ready.json() == {
            "status": "ready",
            "summary": {
                "skills": ["Python"],
                "interests": ["computer engineering"],
                "highlights": None,
                "inferred_interests": [],
            },
        }

        assert generator.calls == [
            "Skills: Python\nInterests: computer engineering",
        ]

        replacement = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert replacement.status_code == 201

        assert replacement.json()["id"] != uploaded["id"]

        assert len(stored_files(runtime_config.storage_root)) == 2

        pending = await client.get(
            SUMMARY_URL,
        )

        assert pending.json() == {
            "status": "pending",
            "summary": None,
        }

        assert await runtime.cleanup_worker.run_once() == ("deleted")

        assert len(stored_files(runtime_config.storage_root)) == 1

        deletion = await client.delete(CV_URL)

        assert deletion.status_code == 204

        assert (await client.get(CV_URL)).status_code == 404

        assert (await client.get(SUMMARY_URL)).status_code == 404

        assert await runtime.cleanup_worker.run_once() == ("deleted")

        assert (
            stored_files(
                runtime_config.storage_root,
            )
            == []
        )

    assert application.state.profile_runtime is None


async def test_missing_teammate_adapters_fail_closed(
    runtime_config,
    new_student,
):
    user_id = await new_student()

    application = build_test_app(
        runtime_config,
        user_id,
    )

    async with running_client(application) as client:
        runtime = application.state.profile_runtime

        assert runtime.profiles is None
        assert runtime.summary_worker is None

        profile = await client.get(
            PROFILE_URL,
        )

        assert profile.status_code == 503

        assert profile.json()["error"]["code"] == ("not_configured")

        update = await client.patch(
            PROFILE_URL,
            json=QUALIFYING_PROFILE,
        )

        assert update.status_code == 503

        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert response.status_code == 201

        summary = await client.get(
            SUMMARY_URL,
        )

        assert summary.json() == {
            "status": "pending",
            "summary": None,
        }


async def test_runtime_upload_gate_precedes_multipart_parsing(
    runtime_config,
    new_student,
):
    user_id = await new_student()

    application = build_test_app(
        runtime_config,
        user_id,
    )

    async with running_client(application) as client:
        runtime = application.state.profile_runtime

        with runtime.upload_gate.slot():
            response = await client.post(
                CV_URL,
                content=b"deliberately invalid multipart body",
                headers={
                    "Content-Type": "text/plain",
                },
            )

            assert response.status_code == 503

            assert response.json()["error"]["code"] == ("cv_upload_busy")

        # Once capacity becomes available, the same malformed
        # request reaches the bounded parser and is rejected.
        response = await client.post(
            CV_URL,
            content=b"deliberately invalid multipart body",
            headers={
                "Content-Type": "text/plain",
            },
        )

        assert response.status_code == 422

        assert response.json()["error"]["code"] == ("invalid_cv_upload")

        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert response.status_code == 201


class RewardProbe:
    """Synthetic reward adapter for transaction-boundary verification.

    This is not a credit ledger and makes no claim about production
    reward idempotency.
    """

    def __init__(
        self,
        session,
        calls,
        *,
        fail=False,
    ):
        self.session = session
        self.calls = calls
        self.fail = fail

    async def reward_profile(
        self,
        user_id,
    ):
        assert self.session.in_transaction()

        # The profile repository's mutation must be visible
        # inside the exact same transaction.
        result = await self.session.execute(
            text(
                """
                SELECT skills ->> 0
                FROM student_profiles
                WHERE user_id = :id
                """
            ),
            {"id": user_id},
        )

        assert result.scalar_one() == "Python"

        self.calls.append(user_id)

        if self.fail:
            raise SQLAlchemyError(
                "Synthetic private reward failure.",
            )


@pytest.mark.parametrize(
    "fail",
    [False, True],
)
async def test_profile_runtime_commits_or_rolls_back_with_reward(
    runtime_config,
    new_student,
    sessions,
    fail,
):
    user_id = await new_student()

    reward_calls = []

    async def reward_factory(session):
        return RewardProbe(
            session,
            reward_calls,
            fail=fail,
        )

    application = build_test_app(
        runtime_config,
        user_id,
        reward_factory=reward_factory,
    )

    async with running_client(application) as client:
        response = await client.patch(
            PROFILE_URL,
            json=QUALIFYING_PROFILE,
        )

        assert reward_calls == [user_id]

        if fail:
            assert response.status_code == 503

            assert response.json()["error"]["code"] == ("profile_unavailable")

            assert "Synthetic private reward failure" not in (response.text)

        else:
            assert response.status_code == 200

            assert response.json()["completeness"]["qualifies_for_reward"]

        # Read using a separate committed PostgreSQL session.
        async with sessions.begin() as session:
            result = await session.execute(
                text(
                    """
                    SELECT skills
                    FROM student_profiles
                    WHERE user_id = :id
                    """
                ),
                {"id": user_id},
            )

            skills = result.scalar_one_or_none()

        if fail:
            assert skills is None

        else:
            assert skills == ["Python"]

        profile = await client.get(
            PROFILE_URL,
        )

        assert profile.status_code == 200

        if fail:
            assert profile.json()["skills"] == []

        else:
            assert profile.json()["skills"] == [
                "Python",
            ]


async def test_account_deletion_cascade_is_cleaned_by_runtime(
    runtime_config,
    new_student,
    sessions,
):
    user_id = await new_student()

    application = build_test_app(
        runtime_config,
        user_id,
    )

    async with running_client(application) as client:
        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert response.status_code == 201

        assert len(stored_files(runtime_config.storage_root)) == 1

        # Simulate the account owner's committed erasure.
        # Authentication's password-confirmation workflow remains
        # outside this module.
        async with sessions.begin() as session:
            await session.execute(
                text(
                    """
                    DELETE FROM users
                    WHERE id = :id
                    """
                ),
                {"id": user_id},
            )

        runtime = application.state.profile_runtime

        assert await runtime.cleanup_worker.run_once() == ("deleted")

        assert (
            stored_files(
                runtime_config.storage_root,
            )
            == []
        )

        response = await client.get(CV_URL)

        assert response.status_code == 403

        assert await runtime.cleanup_worker.run_once() == ("idle")


async def test_configured_runtime_starts_summary_worker(
    runtime_config,
    new_student,
):
    user_id = await new_student()

    config = replace(
        runtime_config,
        worker_poll_seconds=0.05,
    )

    application = build_test_app(
        config,
        user_id,
        switches=Switches(),
        generator=Generator(),
        run_workers=True,
    )

    async with running_client(application) as client:
        response = await upload_cv(
            client,
            config.consent_policy,
        )

        assert response.status_code == 201

        # Observe real background processing through the public API.
        # A bounded timeout prevents an indefinitely hanging test.
        async with asyncio.timeout(10):
            while True:
                summary = await client.get(
                    SUMMARY_URL,
                )

                assert summary.status_code == 200

                if summary.json()["status"] == "ready":
                    break

                await asyncio.sleep(0.05)

        assert summary.json()["summary"]["skills"] == [
            "Python",
        ]

    assert application.state.profile_runtime is None


async def test_incomplete_summary_adapter_configuration_is_rejected(
    runtime_config,
):
    with pytest.raises(
        ProfileRuntimeConfigError,
        match="both switch and generator",
    ):
        async with open_profile_runtime(
            runtime_config,
            switches=Switches(),
            run_workers=False,
        ):
            pytest.fail("Incomplete runtime was started.")


async def test_runtime_rejects_missing_summary_schema(
    database_url,
    tmp_path,
):
    # This test intentionally does not request summary_schema.
    # The database has CV metadata but not summary processing jobs.
    config = ProfileRuntimeConfig(
        database_url=database_url,
        storage_root=tmp_path / "private-cvs",
        storage_id=uuid4(),
        consent_policy=CvConsentPolicy(
            revision="missing-schema-test",
            external_services=(),
        ),
    )

    with pytest.raises(
        ProfileRuntimeConfigError,
        match="persistence is unavailable",
    ):
        async with open_profile_runtime(
            config,
            run_workers=False,
        ):
            pytest.fail("Runtime started without its required schema.")


class MutableSettingsRepository:
    """Synthetic persistence for the real administration reader."""

    def __init__(self):
        self.values = {}
        self.error = None

    async def read_settings(self, keys):
        if self.error is not None:
            raise self.error

        return {key: self.values[key] for key in keys if key in self.values}


async def test_cv_summary_respects_admin_settings(
    runtime_config,
    new_student,
    sessions,
):
    user_id = await new_student()
    settings = MutableSettingsRepository()
    switches = SettingsReader(settings)
    generator = Generator()

    application = build_test_app(
        runtime_config,
        user_id,
        switches=switches,
        generator=generator,
    )

    async with running_client(application) as client:
        runtime = application.state.profile_runtime
        worker = runtime.summary_worker

        assert worker is not None

        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )
        assert response.status_code == 201

        # Missing setting: disabled by default.
        assert await worker.run_once() == "disabled"

        # Explicitly disabled.
        settings.values["ai_feature.cv_summary"] = False
        assert await worker.run_once() == "disabled"

        # Invalid non-boolean value must not enable AI.
        settings.values["ai_feature.cv_summary"] = 1
        assert await worker.run_once() == "disabled"

        # Settings persistence failure must prevent dispatch.
        settings.error = OSError("Synthetic settings failure")

        with pytest.raises(OSError):
            await worker.run_once()

        settings.error = None

        assert generator.calls == []

        async with sessions.begin() as session:
            result = await session.execute(text("SELECT attempt_count FROM cv_summaries"))
            assert result.scalar_one() == 0

        pending = await client.get(SUMMARY_URL)
        assert pending.status_code == 200
        assert pending.json() == {
            "status": "pending",
            "summary": None,
        }

        # Enable through the administration contract.
        settings.values["ai_feature.cv_summary"] = True
        assert await worker.run_once() == "ready"
        assert len(generator.calls) == 1

        ready = await client.get(SUMMARY_URL)
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        # Disabling prevents new processing but preserves
        # the existing valid summary.
        settings.values["ai_feature.cv_summary"] = False
        assert await worker.run_once() == "disabled"
        assert len(generator.calls) == 1

        preserved = await client.get(SUMMARY_URL)
        assert preserved.status_code == 200
        assert preserved.json() == ready.json()


@pytest.mark.parametrize("replace_root", [False, True])
async def test_runtime_restart_rejects_unavailable_original_storage(
    runtime_config,
    new_student,
    sessions,
    replace_root,
):
    user_id = await new_student()
    root = runtime_config.storage_root

    application = build_test_app(
        runtime_config,
        user_id,
    )

    async with running_client(application) as client:
        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert response.status_code == 201
        assert len(stored_files(root)) == 1

        deletion = await client.delete(CV_URL)

        assert deletion.status_code == 204

        # Metadata is deleted, but cleanup has not run.
        assert len(stored_files(root)) == 1

    # The original application has shut down.
    assert application.state.profile_runtime is None

    original_root = root.with_name(
        "disconnected-private-cvs",
    )

    root.rename(original_root)

    if replace_root:
        root.mkdir(mode=0o700)

    # A fresh runtime must not accept a different
    # storage namespace merely because its path matches.
    with pytest.raises(
        ProfileRuntimeConfigError,
        match="storage",
    ):
        async with open_profile_runtime(
            runtime_config,
            run_workers=False,
        ):
            pytest.fail("Runtime accepted unavailable original storage")

    # Failed startup must preserve cleanup obligations.
    async with sessions.begin() as session:
        count = await session.scalar(
            text("""
                SELECT count(*)
                FROM cv_file_intents
                WHERE owner_id = :owner
            """),
            {"owner": user_id},
        )

    assert count == 1

    assert len(stored_files(original_root)) == 1
    assert stored_files(original_root)[0].read_bytes() == PDF


async def test_runtime_restart_with_original_storage_completes_cleanup(
    runtime_config,
    new_student,
    sessions,
):
    user_id = await new_student()

    application = build_test_app(
        runtime_config,
        user_id,
    )

    async with running_client(application) as client:
        response = await upload_cv(
            client,
            runtime_config.consent_policy,
        )

        assert response.status_code == 201

        assert (await client.delete(CV_URL)).status_code == 204

        assert len(stored_files(runtime_config.storage_root)) == 1

    # Restart with the original persistent volume.
    async with open_profile_runtime(
        runtime_config,
        run_workers=False,
    ) as runtime:
        assert (await runtime.cleanup_worker.run_once()) == "deleted"

        assert (await runtime.cleanup_worker.run_once()) == "idle"

    assert stored_files(runtime_config.storage_root) == []

    async with sessions.begin() as session:
        count = await session.scalar(
            text("""
                SELECT count(*)
                FROM cv_file_intents
                WHERE owner_id = :owner
            """),
            {"owner": user_id},
        )

    assert count == 0


@pytest.mark.parametrize("marker_state", ["missing", "wrong", "malformed"])
async def test_runtime_restart_rejects_invalid_storage_marker(runtime_config, marker_state):
    marker = runtime_config.storage_root / STORAGE_ID_FILENAME
    if marker_state == "missing":
        marker.unlink()
    elif marker_state == "wrong":
        marker.write_bytes(str(uuid4()).encode("ascii"))
    else:
        marker.write_bytes(b"invalid marker")
    with pytest.raises(ProfileRuntimeConfigError, match="storage"):
        async with open_profile_runtime(runtime_config, run_workers=False):
            pytest.fail("Runtime accepted an invalid storage marker")
    if marker_state == "missing":
        assert not marker.exists()


async def test_runtime_live_marker_loss_retains_cleanup(runtime_config, new_student, sessions):
    user_id = await new_student()
    application = build_test_app(runtime_config, user_id)
    async with running_client(application) as client:
        response = await upload_cv(client, runtime_config.consent_policy)
        assert response.status_code == 201
        assert (await client.delete(CV_URL)).status_code == 204
        marker = runtime_config.storage_root / STORAGE_ID_FILENAME
        marker.unlink()
        runtime = application.state.profile_runtime
        assert await runtime.cleanup_worker.run_once() == "retry_scheduled"
        assert len(stored_files(runtime_config.storage_root)) == 1
        async with sessions.begin() as session:
            count = await session.scalar(
                text(
                    "SELECT count(*) FROM cv_file_intents WHERE owner_id = :owner AND failed_attempts = 1"
                ),
                {"owner": user_id},
            )
        assert count == 1
        assert not marker.exists()
