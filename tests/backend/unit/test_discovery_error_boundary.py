"""Discovery unexpected-error containment tests (WBS-8.3, NFR-07)."""

import asyncio
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.discovery.main import (
    DiscoveryCacheMiddleware,
    create_app,
)

PRIVATE_MARKER = "synthetic.private@example.test"

STUDENT = CurrentUser(
    id=UUID(int=1),
    role="student",
    verified=True,
)


class FailingDiscoveryService:
    """Simulate an unexpected exception containing synthetic personal data."""

    async def search(
        self,
        student_id: str,
        *,
        limit: int,
    ):
        raise RuntimeError(f"Unexpected repository failure: {PRIVATE_MARKER}")

    async def discover_interests(
        self,
        student_id: str,
    ):
        raise RuntimeError(f"Unexpected repository failure: {PRIVATE_MARKER}")


async def authenticated_student() -> CurrentUser:
    return STUDENT


@pytest.mark.parametrize(
    "path",
    [
        "/discovery/search",
        "/discovery/interests",
    ],
)
def test_unexpected_exception_is_contained_at_asgi_boundary(
    path,
    caplog,
):
    application = create_app(
        discovery_service=FailingDiscoveryService(),
    )

    application.dependency_overrides[authenticate] = authenticated_student

    with TestClient(
        application,
        raise_server_exceptions=True,
    ) as client:
        response = client.post(path)

    assert response.status_code == 500

    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "Something went wrong.",
        }
    }

    assert response.headers["Cache-Control"] == "no-store"

    assert PRIVATE_MARKER not in response.text
    assert PRIVATE_MARKER not in caplog.text

    assert "Unexpected repository failure" not in response.text
    assert "Unexpected repository failure" not in caplog.text


def make_scope():
    """Minimal HTTP scope for direct ASGI middleware testing."""
    return {
        "type": "http",
        "path": "/discovery/search",
        "method": "POST",
        "headers": [],
    }


async def receive():
    return {
        "type": "http.request",
        "body": b"",
        "more_body": False,
    }


@pytest.mark.asyncio
async def test_cancellation_propagates_without_error_response():
    messages = []

    async def send(message):
        messages.append(message)

    async def cancelled_app(scope, receive, send):
        raise asyncio.CancelledError()

    middleware = DiscoveryCacheMiddleware(cancelled_app)

    with pytest.raises(asyncio.CancelledError):
        await middleware(
            make_scope(),
            receive,
            send,
        )

    assert messages == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "send_partial_body",
    [False, True],
)
async def test_post_start_error_is_sanitized_without_second_response(
    send_partial_body,
    caplog,
):
    messages = []

    async def send(message):
        messages.append(message)

    async def failing_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"application/json"),
                ],
            }
        )

        if send_partial_body:
            await send(
                {
                    "type": "http.response.body",
                    "body": b'{"items":',
                    "more_body": True,
                }
            )

        raise RuntimeError(f"Unexpected streaming failure: {PRIVATE_MARKER}")

    middleware = DiscoveryCacheMiddleware(failing_app)

    with pytest.raises(RuntimeError) as captured:
        await middleware(
            make_scope(),
            receive,
            send,
        )

    assert str(captured.value) == ("Discovery response failed after it started.")

    assert captured.value.__cause__ is None
    assert captured.value.__context__ is None

    assert PRIVATE_MARKER not in str(captured.value)
    assert PRIVATE_MARKER not in caplog.text

    starts = [message for message in messages if message["type"] == "http.response.start"]

    assert len(starts) == 1
    assert starts[0]["status"] == 200

    assert (
        b"cache-control",
        b"no-store",
    ) in starts[0]["headers"]

    assert len(messages) == (2 if send_partial_body else 1)


@pytest.mark.asyncio
async def test_normal_asgi_response_preserves_body_and_disables_cache():
    messages = []

    async def send(message):
        messages.append(message)

    async def successful_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"cache-control", b"public, max-age=60"),
                ],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": b'{"outcome":"empty"}',
                "more_body": False,
            }
        )

    middleware = DiscoveryCacheMiddleware(successful_app)

    await middleware(
        make_scope(),
        receive,
        send,
    )

    assert len(messages) == 2
    assert messages[0]["status"] == 200

    cache_headers = [value for name, value in messages[0]["headers"] if name == b"cache-control"]

    assert cache_headers == [b"no-store"]

    assert messages[1]["body"] == b'{"outcome":"empty"}'
    assert messages[1]["more_body"] is False
