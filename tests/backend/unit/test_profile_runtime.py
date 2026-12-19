"""Runtime configuration, resource limits and worker shutdown."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from uuid import UUID, uuid4

import pytest

from app.errors import ApiError
from app.profiles.cv_pdf import CvPdfError
from app.profiles.runtime import run_worker_loop
from app.profiles.runtime_config import (
    ProfileRuntimeConfig,
    ProfileRuntimeConfigError,
)
from app.profiles.runtime_limits import (
    BoundedPdfTextExtractor,
    CvUploadGate,
)

PDF = b"%PDF-1.7 synthetic private document"


@pytest.fixture
def environment(tmp_path):
    return {
        "SYNAPSEITU_PROFILES_ENABLED": "1",
        "SYNAPSEITU_PROFILES_DATABASE_URL": (
            "postgresql+asyncpg://student:synthetic-secret@localhost/synapseitu_test"
        ),
        "SYNAPSEITU_PRIVATE_CV_ROOT": str(tmp_path / "private-cvs"),
        "SYNAPSEITU_PRIVATE_CV_STORAGE_ID": str(uuid4()),
        "SYNAPSEITU_CV_CONSENT_REVISION": "runtime-test-v1",
        "SYNAPSEITU_CV_EXTERNAL_SERVICES": "[]",
    }


def test_runtime_is_disabled_by_default():
    assert ProfileRuntimeConfig.from_env({}) is None


def test_explicit_local_only_runtime_configuration(
    environment,
):
    config = ProfileRuntimeConfig.from_env(
        environment,
    )

    assert config is not None

    assert config.database_url.drivername == "postgresql+asyncpg"

    assert config.consent_policy.external_services == ()

    assert config.storage_root.is_absolute()
    assert config.storage_id == UUID(environment["SYNAPSEITU_PRIVATE_CV_STORAGE_ID"])
    assert not config.storage_root.exists()

    assert config.max_uploads == 2

    assert config.max_pdf_extractions == 2

    assert "synthetic-secret" not in repr(config)


def test_external_service_configuration(environment):
    environment["SYNAPSEITU_CV_EXTERNAL_SERVICES"] = (
        '["Example provider", "Example tracing service"]'
    )

    config = ProfileRuntimeConfig.from_env(
        environment,
    )

    assert config.consent_policy.external_services == (
        "Example provider",
        "Example tracing service",
    )


@pytest.mark.parametrize(
    "setting",
    [
        "SYNAPSEITU_PROFILES_DATABASE_URL",
        "SYNAPSEITU_PRIVATE_CV_ROOT",
        "SYNAPSEITU_PRIVATE_CV_STORAGE_ID",
        "SYNAPSEITU_CV_CONSENT_REVISION",
        "SYNAPSEITU_CV_EXTERNAL_SERVICES",
    ],
)
def test_enabled_runtime_requires_complete_configuration(
    environment,
    setting,
):
    del environment[setting]

    with pytest.raises(
        ProfileRuntimeConfigError,
        match=setting,
    ):
        ProfileRuntimeConfig.from_env(
            environment,
        )


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        (
            "SYNAPSEITU_PROFILES_ENABLED",
            "yes",
        ),
        (
            "SYNAPSEITU_PROFILES_DATABASE_URL",
            "invalid-secret-database-url",
        ),
        (
            "SYNAPSEITU_PROFILES_DATABASE_URL",
            "sqlite:///test.db",
        ),
        (
            "SYNAPSEITU_PRIVATE_CV_ROOT",
            "relative/path",
        ),
        (
            "SYNAPSEITU_CV_EXTERNAL_SERVICES",
            "null",
        ),
        (
            "SYNAPSEITU_CV_EXTERNAL_SERVICES",
            '{"service":"Example"}',
        ),
        (
            "SYNAPSEITU_CV_EXTERNAL_SERVICES",
            "[1]",
        ),
        (
            "SYNAPSEITU_CV_EXTERNAL_SERVICES",
            '["Example", "example"]',
        ),
    ],
)
def test_invalid_runtime_configuration_is_rejected(
    environment,
    setting,
    value,
):
    environment[setting] = value

    with pytest.raises(ProfileRuntimeConfigError) as error:
        ProfileRuntimeConfig.from_env(
            environment,
        )

    assert "invalid-secret-database-url" not in str(
        error.value,
    )


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("storage_id", None),
        ("storage_id", "not-a-uuid"),
        ("storage_id", UUID(int=0)),
        ("pool_size", 0),
        ("max_uploads", -1),
        ("max_pdf_extractions", 0),
        ("worker_poll_seconds", 0),
        ("worker_poll_seconds", float("inf")),
    ],
)
def test_invalid_runtime_limits_are_rejected(
    environment,
    setting,
    value,
):
    config = ProfileRuntimeConfig.from_env(
        environment,
    )

    with pytest.raises(ProfileRuntimeConfigError):
        replace(
            config,
            **{setting: value},
        )


def test_upload_gate_rejects_excess_requests():
    gate = CvUploadGate(limit=1)

    with gate.slot():
        with pytest.raises(ApiError) as error, gate.slot():
            pytest.fail("An excessive upload was admitted.")

        assert error.value.status == 503

        assert error.value.code == "cv_upload_busy"

    # The slot becomes available after the original upload.
    with gate.slot():
        pass


def test_upload_gate_releases_slot_after_error():
    gate = CvUploadGate(limit=1)

    with (
        pytest.raises(
            RuntimeError,
            match="Synthetic upload error",
        ),
        gate.slot(),
    ):
        raise RuntimeError("Synthetic upload error.")

    with gate.slot():
        pass


@pytest.mark.parametrize(
    "limit",
    [0, -1],
)
def test_upload_gate_requires_positive_limit(limit):
    with pytest.raises(ValueError):
        CvUploadGate(limit=limit)


class Extractor:
    def __init__(self):
        self.started = Event()

        self.release = Event()

        self.error = None

    def extract(self, content):
        assert content == PDF

        self.started.set()

        if not self.release.wait(timeout=5):
            raise RuntimeError("Synthetic extraction timed out.")

        if self.error is not None:
            raise self.error

        return "Python and PostgreSQL"


def test_extraction_limit_is_shared_between_threads():
    extractor = Extractor()

    bounded = BoundedPdfTextExtractor(
        extractor,
        limit=1,
    )

    with ThreadPoolExecutor(
        max_workers=1,
    ) as executor:
        first = executor.submit(
            bounded.extract,
            PDF,
        )

        try:
            assert extractor.started.wait(timeout=5)

            with pytest.raises(CvPdfError) as error:
                bounded.extract(PDF)

            assert error.value.code == ("pdf_processing_failed")

        finally:
            extractor.release.set()

        assert first.result(timeout=5) == ("Python and PostgreSQL")

    assert bounded.extract(PDF) == ("Python and PostgreSQL")


def test_extraction_failure_releases_capacity():
    extractor = Extractor()

    extractor.release.set()

    extractor.error = CvPdfError(
        "invalid_pdf",
    )

    bounded = BoundedPdfTextExtractor(
        extractor,
        limit=1,
    )

    with pytest.raises(CvPdfError) as error:
        bounded.extract(PDF)

    assert error.value.code == "invalid_pdf"

    extractor.error = None

    assert bounded.extract(PDF) == ("Python and PostgreSQL")


@pytest.mark.parametrize(
    "limit",
    [0, -1],
)
def test_extraction_limit_must_be_positive(limit):
    with pytest.raises(ValueError):
        BoundedPdfTextExtractor(
            Extractor(),
            limit=limit,
        )


async def test_worker_does_not_run_after_stop():
    stop = asyncio.Event()

    stop.set()

    async def operation():
        pytest.fail("Stopped worker was executed.")

    await run_worker_loop(
        name="test",
        operation=operation,
        stop=stop,
        poll_seconds=60,
    )


async def test_worker_finishes_current_iteration_before_shutdown():
    stop = asyncio.Event()

    started = asyncio.Event()
    release = asyncio.Event()

    calls = []

    async def operation():
        calls.append("begin")

        started.set()

        await release.wait()

        calls.append("finish")

        return "deleted"

    task = asyncio.create_task(
        run_worker_loop(
            name="test",
            operation=operation,
            stop=stop,
            poll_seconds=60,
        )
    )

    try:
        await asyncio.wait_for(
            started.wait(),
            timeout=5,
        )

        stop.set()

        await asyncio.sleep(0)

        assert not task.done()

    finally:
        stop.set()
        release.set()

        await asyncio.wait_for(
            task,
            timeout=5,
        )

    assert calls == [
        "begin",
        "finish",
    ]


async def test_worker_polling_stops_without_waiting_full_interval():
    stop = asyncio.Event()

    completed = asyncio.Event()

    async def operation():
        completed.set()

        return "idle"

    task = asyncio.create_task(
        run_worker_loop(
            name="test",
            operation=operation,
            stop=stop,
            poll_seconds=60,
        )
    )

    try:
        await asyncio.wait_for(
            completed.wait(),
            timeout=5,
        )

    finally:
        stop.set()

        await asyncio.wait_for(
            task,
            timeout=5,
        )


async def test_worker_errors_do_not_log_private_details(
    caplog,
):
    stop = asyncio.Event()

    private_detail = "synthetic-private-CV-content"

    async def operation():
        stop.set()

        raise RuntimeError(
            private_detail,
        )

    await run_worker_loop(
        name="cv_summary",
        operation=operation,
        stop=stop,
        poll_seconds=60,
    )

    assert "RuntimeError" in caplog.text

    assert private_detail not in caplog.text


async def test_worker_exhaustion_is_observable(caplog):
    stop = asyncio.Event()

    async def operation():
        stop.set()

        return "exhausted"

    await run_worker_loop(
        name="cv_cleanup",
        operation=operation,
        stop=stop,
        poll_seconds=60,
    )

    assert "exhausted" in caplog.text


@pytest.mark.parametrize("value", ["not-a-uuid", str(UUID(int=0))])
def test_invalid_persistent_storage_configuration(environment, value):
    environment["SYNAPSEITU_PRIVATE_CV_STORAGE_ID"] = value
    with pytest.raises(ProfileRuntimeConfigError, match="storage identity"):
        ProfileRuntimeConfig.from_env(environment)
