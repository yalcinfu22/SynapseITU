from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app import delivery_worker, outbox
from app.auth.browser import CookieTransport
from app.auth.deletion import account_deletion_router
from app.auth.tokens import AccessTokenConfig
from app.main import create_app


def test_the_real_outbox_writer_satisfies_the_deletion_interface_and_stays_unmounted():
    router = account_deletion_router(
        AsyncMock(),
        AccessTokenConfig(b"A" * 32, "test", "auth"),
        CookieTransport("https://synapse.example"),
        AsyncMock(),
        AsyncMock(),
        outbox.enqueue_file_erasure,
    )
    assert any(route.path.endswith("/auth/account-deletions") for route in router.routes)
    assert "/auth/account-deletions" not in create_app().openapi()["paths"]


async def test_cleanup_intent_accepts_only_opaque_object_ids():
    for invalid in ("00000000-0000-0000-0000-000000000001", 1, None):
        with pytest.raises(ValueError):
            await outbox.enqueue_file_erasure(AsyncMock(), invalid)  # type: ignore[arg-type]
    assert isinstance(UUID(int=1), UUID)


def test_the_delivery_worker_never_runs_file_erasure():
    assert outbox.FILE_ERASURE not in delivery_worker.READY_TOPICS
    source = Path(delivery_worker.__file__).read_text(encoding="utf-8")
    assert "process_file_erasure" not in source
