"""Opt-in deployed composition with real PostgreSQL, PDF and offline AI."""

import asyncio
import json
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest
from postgres import drop_database, new_database, requires_postgres, url
from sqlalchemy import make_url

from app.ai import AISettings
from app.auth.current_user import CurrentUser, authenticate
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL
from app.cv_summary.runtime import CvSummaryConfig
from app.db import async_database_url
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_pdf import PypdfTextExtractor
from app.profiles.cv_storage import STORAGE_ID_FILENAME
from app.profiles.runtime_config import ProfileRuntimeConfig

pytestmark = requires_postgres
CV = "/profiles/me/cv"


def synthetic_pdf(*lines: str) -> bytes:
    # Use distinct PDF text lines so extraction preserves the metadata and ownership scope.
    lines = lines or ("Skills: Python",)
    stream = (
        b"BT /F1 12 Tf 14 TL 72 720 Td "
        + b" T* ".join(b"(" + line.encode("ascii") + b") Tj" for line in lines)
        + b" ET"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        (f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"),
    ]

    document = bytearray(b"%PDF-1.4\n")
    offsets = []

    for number, content in enumerate(objects, 1):
        offsets.append(len(document))
        document.extend(f"{number} 0 obj\n".encode())
        document.extend(content + b"\nendobj\n")

    xref = len(document)
    document.extend(b"xref\n0 6\n0000000000 65535 f \n")

    for offset in offsets:
        document.extend(f"{offset:010d} 00000 n \n".encode())

    document.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())

    return bytes(document)


@pytest.fixture(scope="module")
def database():
    name = new_database("head")
    try:
        yield name
    finally:
        drop_database(name)


async def test_configured_summary_worker_and_reader(database, tmp_path):
    identity = uuid4()
    consent = CvConsentPolicy(revision="summary-runtime-test", external_services=())
    root = tmp_path / "private-cvs"
    root.mkdir(mode=0o700)
    storage_id = uuid4()
    (root / STORAGE_ID_FILENAME).write_text(str(storage_id), encoding="ascii")
    profile = ProfileRuntimeConfig(
        database_url=make_url(async_database_url(url(database))),
        storage_root=root,
        consent_policy=consent,
        storage_id=storage_id,
        worker_poll_seconds=0.05,
    )
    messages = []

    def provider(request):
        assert str(request.url) == LOCAL_CV_BASE_URL + "/chat/completions"
        body = json.loads(request.content)
        messages.append(body["messages"])
        # First response fails schema; second includes one unsupported skill.
        result = (
            {"skills": "Python"}
            if len(messages) == 1
            else {"skills": ["Python", "Rust"], "interests": []}
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    connection = await asyncpg.connect(url(database))
    try:
        await connection.execute(
            """INSERT INTO users (id, email, name, password_hash, role, verified_at)
               VALUES ($1, $2, 'Synthetic Student', 'test-hash', 'student', now())""",
            identity,
            f"{identity}@example.test",
        )
        await connection.execute("INSERT INTO student_profiles (user_id) VALUES ($1)", identity)
        await connection.execute("DELETE FROM app_settings WHERE key = 'ai_feature.cv_summary'")
        application = create_app(
            database_url=url(database),
            profile_config=profile,
            cv_summary_config=CvSummaryConfig(
                AISettings(llm_base_url=LOCAL_CV_BASE_URL),
                transport=httpx.MockTransport(provider),
            ),
            cv_extractor=PypdfTextExtractor(),
        )
        application.dependency_overrides[authenticate] = lambda: CurrentUser(
            id=identity, role="student", verified=True
        )
        port = application.state.ai_search_service.summaries
        assert await port.text(str(identity)) is None

        async with (
            application.router.lifespan_context(application),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application), base_url="http://test"
            ) as client,
        ):
            worker = application.state.profile_runtime.summary_worker
            assert worker is not None
            backend = worker._generator.gateway.backend

            async def upload(*lines: str):
                response = await client.post(
                    CV,
                    files={
                        "file": (
                            "synthetic.pdf",
                            synthetic_pdf(*lines),
                            "application/pdf",
                        )
                    },
                    data={"accepted": "true", "consent_version": consent.version},
                )
                assert response.status_code == 201, response.text
                return UUID(response.json()["id"])

            first_id = await upload("References: not available", "Skills: Python")
            assert await worker.run_once() == "disabled"
            assert not messages
            assert await port.text(str(identity)) is None
            assert (await client.get(CV + "/summary")).json() == {
                "status": "pending",
                "summary": None,
            }
            assert (
                await connection.fetchval(
                    "SELECT attempt_count FROM cv_summaries WHERE cv_document_id = $1",
                    first_id,
                )
                == 0
            )

            await connection.execute("""
                INSERT INTO app_settings (key, value, updated_at)
                VALUES ('ai_feature.cv_summary', 'true'::jsonb, now())
            """)
            async with asyncio.timeout(10):
                for _ in range(200):
                    response = await client.get(CV + "/summary")
                    assert response.status_code == 200, response.text
                    if response.json()["status"] == "ready":
                        break
                    await asyncio.sleep(0.05)
                else:
                    pytest.fail("Configured summary worker did not publish a ready result")
            # The CV has too little text for the paragraph: no second request is made.
            lists = {"skills": ["Python"], "interests": []}
            without_paragraph = lists | {"highlights": None, "inferred_interests": []}
            assert response.json() == {"status": "ready", "summary": without_paragraph}
            assert response.headers["cache-control"] == "no-store"
            assert len(messages) == 2
            assert messages[0] == messages[1]
            assert messages[0][-1]["content"] == "Skills: Python"
            assert json.loads(await port.text(str(identity))) == lists
            assert (
                await connection.fetchval("SELECT count(*) FROM cv_summary_dispatch_intents") == 0
            )

            unsafe_id = await upload("Skills: Python", "Not my own qualifications.")
            assert unsafe_id != first_id
            async with asyncio.timeout(10):
                while True:
                    response = await client.get(CV + "/summary")
                    assert response.status_code == 200, response.text
                    if response.json()["status"] == "unsupported":
                        break
                    await asyncio.sleep(0.05)
            assert response.json() == {"status": "unsupported", "summary": None}
            assert len(messages) == 2
            assert await port.text(str(identity)) is None
            assert await connection.fetchval(
                "SELECT next_attempt_at = 'infinity'::timestamptz FROM cv_summaries WHERE cv_document_id=$1",
                unsafe_id,
            )
            assert await worker.run_once() == "idle"
            recovered_id = await upload("Skills: Python")
            assert recovered_id != unsafe_id
            async with asyncio.timeout(10):
                while True:
                    response = await client.get(CV + "/summary")
                    assert response.status_code == 200, response.text
                    if response.json()["status"] == "ready":
                        break
                    await asyncio.sleep(0.05)
            assert response.json()["summary"] == without_paragraph
            assert len(messages) == 3

            await connection.execute(
                "UPDATE app_settings SET value = 'false'::jsonb WHERE key = 'ai_feature.cv_summary'"
            )
            replacement_id = await upload()
            assert replacement_id != first_id
            assert await port.text(str(identity)) is None
            assert await worker.run_once() == "disabled"
            assert len(messages) == 3
            assert (
                await connection.fetchval(
                    "SELECT count(*) FROM cv_summaries WHERE cv_document_id = $1",
                    first_id,
                )
                == 0
            )
            assert (await client.delete(CV)).status_code == 204
            assert await port.text(str(identity)) is None
            assert (await client.get(CV + "/summary")).status_code == 404

        assert backend.client.is_closed
        assert await port.text(str(identity)) is None
    finally:
        await connection.close()
