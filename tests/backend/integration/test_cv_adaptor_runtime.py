"""Assembled HTTP workflow over the complete migrated database."""

import asyncio
import json
from uuid import uuid4

import asyncpg
import httpx
import pytest
from postgres import alembic, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import make_url

from app.ai import AISettings
from app.auth.current_user import CurrentUser, authenticate
from app.cv_adaptor.execution import RequestIdentity, RunClaim
from app.cv_adaptor.runtime import CvAdaptorConfig
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL
from app.db import async_database_url
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_pdf import PypdfTextExtractor
from app.profiles.cv_storage import STORAGE_ID_FILENAME
from app.profiles.runtime_config import ProfileRuntimeConfig

pytestmark = requires_postgres


def synthetic_pdf() -> bytes:
    stream = b"BT /F1 12 Tf 72 720 Td (Skills: Python) Tj ET"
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
        alembic(name, "downgrade", "cv_summary_jobs")

        rows = query(
            name,
            "SELECT to_regclass('cv_adaptations') IS NULL AS removed",
        )
        assert rows[0]["removed"]

        alembic(name, "upgrade", "head")
        yield name
    finally:
        drop_database(name)


async def test_mounted_cv_adaptor_workflow(database, tmp_path):
    connection = await asyncpg.connect(url(database))

    student_id = uuid4()
    institution_id = uuid4()
    opportunity_id = uuid4()
    requirement_id = uuid4()

    consent = CvConsentPolicy(revision="runtime-test", external_services=())

    root = tmp_path / "private-cvs"
    root.mkdir(mode=0o700)

    storage_id = uuid4()
    (root / STORAGE_ID_FILENAME).write_text(str(storage_id), encoding="ascii")

    config = ProfileRuntimeConfig(
        database_url=make_url(async_database_url(url(database))),
        storage_root=root,
        storage_id=storage_id,
        consent_policy=consent,
        worker_poll_seconds=0.1,
    )

    calls = []

    def provider(request):
        assert str(request.url) == LOCAL_CV_BASE_URL + "/chat/completions"
        calls.append(1)

        draft = {
            "assessments": [
                {
                    "requirement_id": str(requirement_id),
                    "status": "met",
                    "evidence_ids": ["ev-1"],
                }
            ],
            "suggestions": [
                {
                    "kind": "highlight",
                    "evidence_ids": ["ev-1"],
                }
            ],
        }

        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(draft)}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 10,
                },
            },
        )

    ai = CvAdaptorConfig(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL),
        transport=httpx.MockTransport(provider),
    )

    try:
        await connection.execute(
            """
            INSERT INTO users
                (id, email, name, password_hash, role, verified_at)
            VALUES ($1, $2, 'Synthetic Student', 'test-hash', 'student', now())
            """,
            student_id,
            f"{student_id}@example.test",
        )

        await connection.execute(
            "INSERT INTO student_profiles (user_id) VALUES ($1)",
            student_id,
        )

        await connection.execute(
            "INSERT INTO institutions (id, name) VALUES ($1, 'Synthetic University')",
            institution_id,
        )

        await connection.execute(
            """
            INSERT INTO opportunities
                (id, institution_id, title, description,
                 deadline, status, published_at)
            VALUES ($1, $2, 'Research', 'Python',
                    now() + interval '7 days', 'open', now())
            """,
            opportunity_id,
            institution_id,
        )

        await connection.execute(
            """
            INSERT INTO opportunity_requirements
                (id, opportunity_id, position, rule_type, threshold)
            VALUES ($1, $2, 0, 'skill', '{"skill":"Python"}'::jsonb)
            """,
            requirement_id,
            opportunity_id,
        )

        await connection.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES ('ai_feature.cv_adaptor', 'true'::jsonb, now())
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
            """
        )

        application = create_app(
            database_url=url(database),
            profile_config=config,
            cv_adaptor_config=ai,
            cv_extractor=PypdfTextExtractor(),
        )

        async def authenticate_student():
            return CurrentUser(id=student_id, role="student", verified=True)

        application.dependency_overrides[authenticate] = authenticate_student

        pdf = synthetic_pdf()

        request = {
            "opportunity_id": str(opportunity_id),
            "key": str(uuid4()),
        }

        async with (
            application.router.lifespan_context(application),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application),
                base_url="http://test",
            ) as client,
        ):
            upload = await client.post(
                "/profiles/me/cv",
                files={"file": ("synthetic.pdf", pdf, "application/pdf")},
                data={
                    "accepted": "true",
                    "consent_version": consent.version,
                },
            )
            assert upload.status_code == 201, upload.text

            preflight = await client.post("/cv-adaptations/preflight", json=request)
            assert preflight.status_code == 200, preflight.text
            assert preflight.json()["outcome"] == "ready_ordinary"
            assert not calls

            result = await client.post("/cv-adaptations", json=request)
            assert result.status_code == 201, result.text

            adaptation_id = result.json()["id"]
            assert result.json()["assessments"][0]["status"] == "met"

            replay = await client.post("/cv-adaptations", json=request)
            assert replay.status_code == 201
            assert replay.json() == result.json()
            assert len(calls) == 1

            resource = f"/cv-adaptations/{adaptation_id}"

            original = await client.get(resource + "/export")
            assert original.status_code == 200
            assert original.content == pdf

            decision = await client.patch(
                resource + "/suggestions/0",
                json={"decision": "accepted"},
            )
            assert decision.status_code == 200, decision.text
            assert decision.json()["decision"] == "accepted"

            adapted = await client.get(resource + "/export")
            assert adapted.status_code == 200
            assert adapted.headers["content-type"].startswith("text/html")
            assert adapted.headers["cache-control"] == "no-store"

            runtime = application.state.profile_runtime.cv_adaptor

            outstanding = await runtime.store.admit(
                RequestIdentity(student_id, uuid4(), opportunity_id),
                confirmed_cost=None,
            )
            assert isinstance(outstanding, RunClaim)

            await connection.execute(
                """
                    UPDATE cv_adaptor_claims
                    SET admitted_at = clock_timestamp() - interval '10 minutes',
                        lease_until = clock_timestamp() - interval '5 minutes'
                    WHERE run_id = $1
                    """,
                outstanding.run_id,
            )

            async with asyncio.timeout(10):
                for _ in range(100):
                    state = await connection.fetchval(
                        "SELECT state FROM credit_cv_runs WHERE id = $1",
                        outstanding.run_id,
                    )
                    if state == "failed":
                        break
                    await asyncio.sleep(0.1)
                else:
                    pytest.fail("Recovery worker did not settle the run")

            assert not await connection.fetchval(
                "SELECT 1 FROM cv_adaptor_claims WHERE run_id = $1",
                outstanding.run_id,
            )

            assert len(calls) == 1

        assert application.state.profile_runtime is None

    finally:
        await connection.close()
