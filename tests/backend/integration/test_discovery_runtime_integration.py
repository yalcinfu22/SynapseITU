"""Opt-in standalone Discovery runtime with real PostgreSQL and bearer sessions."""

import asyncio
import os
import socket
import sys
from contextlib import asynccontextmanager
from uuid import uuid4

import asyncpg
import httpx
import pytest
from postgres import BACKEND, drop_database, new_database, requires_postgres, url
from sqlalchemy import make_url

from app.auth.browser import CookieTransport
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig, create_access_token
from app.db import async_database_url
from app.discovery.gateway import LOCAL_DISCOVERY_URL, DiscoveryGateway
from app.discovery.main import create_app
from app.discovery.runtime import DiscoveryRuntimeConfig
from app.main import create_app as create_backend_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.runtime_config import ProfileRuntimeConfig

pytestmark = requires_postgres


@pytest.fixture
def database():
    name = new_database("head")
    try:
        yield name
    finally:
        drop_database(name)


@asynccontextmanager
async def running_discovery(config, monkeypatch):
    # An ephemeral loopback port keeps the test independent of any developer server.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    endpoint = f"http://127.0.0.1:{port}"
    monkeypatch.setattr("app.discovery.gateway.LOCAL_DISCOVERY_URL", endpoint)
    env = {
        **os.environ,
        "DATABASE_URL": config.database_url,
        "SYNAPSEITU_PROFILES_ENABLED": "1",
        "SYNAPSEITU_PROFILES_DATABASE_URL": config.profiles.database_url.render_as_string(
            hide_password=False
        ),
        "SYNAPSEITU_PRIVATE_CV_ROOT": str(config.profiles.storage_root),
        "SYNAPSEITU_PRIVATE_CV_STORAGE_ID": str(config.profiles.storage_id),
        "SYNAPSEITU_CV_CONSENT_REVISION": config.profiles.consent_policy.revision,
        "SYNAPSEITU_CV_EXTERNAL_SERVICES": "[]",
        "AUTH_SIGNING_KEY": config.auth.tokens.signing_key.decode(),
        "AUTH_ISSUER": config.auth.tokens.issuer,
        "AUTH_AUDIENCE": config.auth.tokens.audience,
        "AUTH_BROWSER_ORIGIN": "https://example.test",
        "AUTH_LOCAL_DEVELOPMENT": "false",
        "SYNAPSEITU_DISCOVERY_ENABLED": "1",
        "SYNAPSEITU_DISCOVERY_EMBEDDINGS_ENABLED": "0",
    }
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "uvicorn",
        "app.discovery.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-access-log",
        cwd=BACKEND,
        env=env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=1.0) as probe:
            async with asyncio.timeout(20):
                while True:
                    assert process.returncode is None, "Discovery process exited before readiness"
                    try:
                        response = await probe.get(endpoint + "/health")
                    except httpx.HTTPError:
                        await asyncio.sleep(0.1)
                        continue
                    if response.status_code == 200 and response.json() == {
                        "status": "ok",
                        "service": "discovery",
                    }:
                        break
                    await asyncio.sleep(0.1)
        yield
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                process.kill()
                await process.wait()


@pytest.mark.parametrize("real_process", [False, True], ids=["asgi", "loopback-process"])
async def test_standalone_auth_current_sources_catalogue_and_switch(
    database, tmp_path, monkeypatch, real_process
):
    consent = CvConsentPolicy(revision="discovery-test", external_services=())
    tokens = AccessTokenConfig(b"test-signing-key-for-discovery-only!!", "test", "test")
    config = DiscoveryRuntimeConfig(
        database_url=url(database),
        profiles=ProfileRuntimeConfig(
            database_url=make_url(async_database_url(url(database))),
            storage_root=tmp_path,
            storage_id=uuid4(),
            consent_policy=consent,
        ),
        auth=AuthSettings(tokens, CookieTransport("https://example.test")),
        embedding=None,
    )
    student, other, owner, institution, document = (uuid4() for _ in range(5))
    connection = await asyncpg.connect(url(database))
    try:

        async def seed_user(user_id, role, verified=True):
            await connection.execute(
                """INSERT INTO users (id, email, name, password_hash, role, verified_at)
                   VALUES ($1, $2, 'Synthetic User', 'test-hash', $3,
                           CASE WHEN $4 THEN now() ELSE NULL END)""",
                user_id,
                f"{user_id}@example.test",
                role,
                verified,
            )
            jti = uuid4()
            await connection.execute(
                """INSERT INTO auth_sessions (id, user_id, access_jti, expires_at)
                   VALUES ($1, $2, $3, now() + interval '1 hour')""",
                uuid4(),
                user_id,
                jti,
            )
            return {"Authorization": "Bearer " + create_access_token(user_id, tokens, token_id=jti)}

        headers = await seed_user(student, "student")
        other_headers = await seed_user(other, "student")
        owner_headers = await seed_user(owner, "owner")
        unverified_headers = await seed_user(uuid4(), "student", verified=False)
        await connection.execute(
            "INSERT INTO student_profiles (user_id, interests) VALUES ($1, '[\"Robotics\"]')",
            student,
        )
        await connection.execute(
            """INSERT INTO cv_documents
               (id, user_id, storage_key, size_bytes, consent_version, consented_at, uploaded_at)
               VALUES ($1, $2, $3, 1024, $4, now(), now())""",
            document,
            student,
            uuid4(),
            consent.version,
        )
        await connection.execute(
            """INSERT INTO cv_summaries (cv_document_id, status, summary)
               VALUES ($1, 'ready', '{"skills":["Python"],"interests":["Vision"]}')""",
            document,
        )
        await connection.execute(
            "INSERT INTO institutions (id, name) VALUES ($1, 'Synthetic Institute')",
            institution,
        )

        async def opportunity(title, status, published):
            identity = uuid4()
            await connection.execute(
                """INSERT INTO opportunities
                   (id, owner_id, institution_id, title, description, status, deadline, published_at)
                   VALUES ($1, $2, $3, $4, 'Synthetic research', $5,
                           now() + interval '1 day', CASE WHEN $6 THEN now() ELSE NULL END)""",
                identity,
                owner,
                institution,
                title,
                status,
                published,
            )
            return str(identity)

        expected = {
            await opportunity("Python research", "open", True),
            await opportunity("Python course", "closed", True),
            await opportunity("Python archive", "archived", True),
        }
        await opportunity("Python draft", "draft", False)
        await opportunity("Python never published", "archived", False)
        robots = await opportunity("Robotics research", "open", True)
        vision = await opportunity("Vision research", "open", True)
        await connection.execute(
            """INSERT INTO app_settings (key, value, updated_at)
               VALUES ('ai_feature.discovery', 'true', now())
               ON CONFLICT (key) DO UPDATE SET value = 'true', updated_at = now()"""
        )
        app = create_app(runtime_config=config)
        pause_forward = False
        forward_entered, release_forward = asyncio.Event(), asyncio.Event()

        async def loopback(request):
            if pause_forward and request.url.path == "/discovery/interests":
                forward_entered.set()
                await release_forward.wait()
            assert str(request.url).startswith(LOCAL_DISCOVERY_URL + "/discovery/")
            # Separate ASGI applications with real token/session and data checks;
            # MockTransport substitutes only the network hop in this regression.
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=LOCAL_DISCOVERY_URL
            ) as private:
                return await private.request(
                    request.method,
                    request.url.path,
                    headers=request.headers,
                    content=request.content,
                )

        if real_process:
            gateway = DiscoveryGateway()
            runtime = running_discovery(config, monkeypatch)
        else:
            gateway = DiscoveryGateway(transport=httpx.MockTransport(loopback))
            runtime = app.router.lifespan_context(app)
        backend = create_backend_app(
            database_url=url(database),
            auth=config.auth,
            discovery_gateway=gateway,
        )
        async with (
            backend.router.lifespan_context(backend),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=backend), base_url="http://test"
            ) as client,
        ):
            async with runtime:

                async def search(path="/discovery/search", auth=headers):
                    response = await client.post(path, headers=auth)
                    assert response.headers["cache-control"] == "no-store"
                    return response

                assert (await search("/discovery/availability", auth={})).status_code == 401
                assert (await search("/discovery/availability")).json() == {"enabled": True}
                assert (await search(auth={})).status_code == 401
                assert (await search(auth=owner_headers)).status_code == 403
                assert (await search(auth=unverified_headers)).status_code == 403
                result = await search()
                assert result.status_code == 200, result.text
                assert result.json()["mode"] == "full_text"
                assert {item["opportunity_id"] for item in result.json()["items"]} == expected | {
                    vision
                }
                assert (await search(auth=other_headers)).json()["outcome"] == "no_cv_summary"
                interests = (await search("/discovery/interests")).json()
                assert [item["opportunity_id"] for item in interests["items"]] == [robots]
                await connection.execute(
                    "UPDATE student_profiles SET interests = '[]' WHERE user_id = $1", student
                )
                interests = (await search("/discovery/interests")).json()
                assert [item["opportunity_id"] for item in interests["items"]] == [vision]
                await connection.execute(
                    "UPDATE cv_documents SET consent_version = $1 WHERE id = $2", "0" * 64, document
                )
                assert (await search()).json()["outcome"] == "no_cv_summary"
                assert (await search("/discovery/interests")).json()["outcome"] == "no_interests"
                await connection.execute(
                    "UPDATE app_settings SET value = 'false' WHERE key = 'ai_feature.discovery'"
                )
                assert (await search("/discovery/availability")).json() == {"enabled": False}
                assert (await search()).json()["outcome"] == "switch_off"
                await connection.execute(
                    "UPDATE users SET suspended_at = now() WHERE id = $1", other
                )
                assert (await search(auth=other_headers)).status_code == 403
                await connection.execute(
                    "UPDATE auth_sessions SET revoked_at = now() WHERE user_id = $1", other
                )
                assert (await search(auth=other_headers)).status_code == 401
                if not real_process:
                    # The gateway has already admitted this request. Deletion must
                    # still be checked by the independent Discovery boundary.
                    pause_forward = True
                    pending = asyncio.create_task(search("/discovery/interests"))
                    try:
                        await asyncio.wait_for(forward_entered.wait(), timeout=5)
                        await connection.execute("DELETE FROM users WHERE id = $1", student)
                    finally:
                        release_forward.set()
                    stale = await asyncio.wait_for(pending, timeout=5)
                    assert stale.status_code == 401
                    assert "items" not in stale.json()
                else:
                    await connection.execute("DELETE FROM users WHERE id = $1", student)
                assert (await search()).status_code == 401
                assert (await search("/discovery/interests")).status_code == 401
            if real_process:
                # Use a fresh, valid student session so failure is from the
                # dead Discovery process, not authentication.
                active_headers = await seed_user(uuid4(), "student")
                unavailable = await client.post("/discovery/search", headers=active_headers)
                assert unavailable.status_code == 503
                assert unavailable.json()["error"]["code"] == "discovery_unavailable"
                assert unavailable.headers["cache-control"] == "no-store"
                assert (await client.get("/health")).json() == {
                    "status": "ok",
                    "service": "backend",
                }
        assert not list(tmp_path.iterdir())
    finally:
        await connection.close()
