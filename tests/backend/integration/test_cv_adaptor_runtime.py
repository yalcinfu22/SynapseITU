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
from app.credits.ledger import Transfer, post_transfer, user_account
from app.cv_adaptor.execution import RequestIdentity, RunClaim
from app.cv_adaptor.runtime import CvAdaptorConfig
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL
from app.cv_summary.runtime import CvSummaryConfig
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


@pytest.fixture
def database():
    name = new_database("head")

    try:
        alembic(name, "downgrade", "password_reset_jobs")

        rows = query(
            name,
            """SELECT to_regclass('cv_adaptations') IS NULL AS removed,
                      to_regclass('password_reset_jobs') IS NOT NULL AS password_reset_present""",
        )
        assert rows[0]["removed"]
        assert rows[0]["password_reset_present"]

        alembic(name, "upgrade", "head")
        yield name
    finally:
        drop_database(name)


@pytest.mark.parametrize("with_summary", [False, True], ids=["adaptor-only", "combined"])
async def test_mounted_cv_adaptor_workflow(database, tmp_path, with_summary):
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
    fail_next = []

    def provider(request):
        assert str(request.url) == LOCAL_CV_BASE_URL + "/chat/completions"
        calls.append(1)
        if fail_next:
            fail_next.pop()
            return httpx.Response(400, json={"error": {"message": "synthetic rejection"}})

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

    summary_calls = []

    def summary_provider(request):
        assert str(request.url) == LOCAL_CV_BASE_URL + "/chat/completions"
        summary_calls.append(json.loads(request.content)["messages"])
        result = {"skills": ["Python"], "interests": []}
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(result)}}]},
        )

    summary_ai = (
        CvSummaryConfig(
            AISettings(llm_base_url=LOCAL_CV_BASE_URL),
            transport=httpx.MockTransport(summary_provider),
        )
        if with_summary
        else None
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
        await connection.execute("DELETE FROM app_settings WHERE key = 'ai_feature.cv_summary'")

        application = create_app(
            database_url=url(database),
            profile_config=config,
            cv_adaptor_config=ai,
            cv_summary_config=summary_ai,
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
            profile_runtime = application.state.profile_runtime
            runtime = profile_runtime.cv_adaptor
            assert runtime is not None and runtime.backend is not None
            adaptor_backend = runtime.backend
            summary_worker = profile_runtime.summary_worker
            assert (summary_worker is not None) == with_summary
            summary_backend = (
                summary_worker._generator.gateway.backend if summary_worker is not None else None
            )

            upload = await client.post(
                "/profiles/me/cv",
                files={"file": ("synthetic.pdf", pdf, "application/pdf")},
                data={
                    "accepted": "true",
                    "consent_version": consent.version,
                },
            )
            assert upload.status_code == 201, upload.text

            if summary_worker is not None:
                assert await summary_worker.run_once() == "disabled"
                assert not summary_calls
                pending = await client.get("/profiles/me/cv/summary")
                assert pending.status_code == 200, pending.text
                assert pending.json() == {"status": "pending", "summary": None}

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

            # Ordinary-run retries must not consume another quota or charge credits.
            runs = await connection.fetch(
                "SELECT state, cost FROM credit_cv_runs WHERE user_id = $1",
                student_id,
            )
            assert [dict(run) for run in runs] == [{"state": "succeeded", "cost": 0}]
            assert (
                await connection.fetchval(
                    "SELECT used_count FROM ai_monthly_usage WHERE user_id = $1",
                    student_id,
                )
                == 1
            )

            if with_summary:
                # The summary switch is independent of the already working adaptor.
                assert not summary_calls
                await connection.execute(
                    """
                    INSERT INTO app_settings (key, value, updated_at)
                    VALUES ('ai_feature.cv_summary', 'true'::jsonb, now())
                    """
                )
                async with asyncio.timeout(10):
                    for _ in range(100):
                        ready = await client.get("/profiles/me/cv/summary")
                        assert ready.status_code == 200, ready.text
                        if ready.json()["status"] == "ready":
                            break
                        await asyncio.sleep(0.1)
                    else:
                        pytest.fail("Summary worker did not publish a ready result")
                assert ready.json() == {
                    "status": "ready",
                    "summary": {
                        "skills": ["Python"],
                        "interests": [],
                        "highlights": None,
                        "inferred_interests": [],
                    },
                }
                assert len(summary_calls) == 1
                assert summary_calls[0][-1]["content"] == "Skills: Python"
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

            if not with_summary:
                await check_paid_workflow(
                    connection, client, student_id, opportunity_id, pdf, calls, fail_next
                )

            if with_summary:
                await connection.execute(
                    """UPDATE app_settings SET value = 'false'::jsonb
                       WHERE key = 'ai_feature.cv_adaptor'"""
                )
                disabled = await client.post(
                    "/cv-adaptations/preflight",
                    json={**request, "key": str(uuid4())},
                )
                assert disabled.status_code == 200, disabled.text
                assert disabled.json()["outcome"] == "switch_off"
                still_ready = await client.get("/profiles/me/cv/summary")
                assert still_ready.status_code == 200, still_ready.text
                assert still_ready.json() == ready.json()
                assert len(summary_calls) == 1

        assert application.state.profile_runtime is None
        assert adaptor_backend.client.is_closed
        if summary_backend is not None:
            assert summary_backend.client.is_closed

    finally:
        await connection.close()


async def check_paid_workflow(
    connection, client, student_id, opportunity_id, pdf, calls, fail_next
):
    """UC-24: mounted admission, paid replay, export and durable refund."""

    async def options():
        response = await client.get("/credits/ai-allowance")
        assert response.status_code == 200, response.text
        return response.json()

    async def run_for(request):
        return await connection.fetchrow(
            """SELECT id, state, cost, quota_id, escrow_key
               FROM credit_cv_runs WHERE user_id = $1 AND request_key = $2""",
            student_id,
            request["key"],
        )

    async def set_setting(key, value):
        await connection.execute(
            """INSERT INTO app_settings (key, value, updated_at)
               VALUES ($1, $2::jsonb, now())
               ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""",
            key,
            json.dumps(value),
        )

    async def assert_settlement(run, kind):
        assert run["quota_id"] is None
        assert run["cost"] == cost
        assert run["escrow_key"] is not None
        assert (
            await connection.fetchval(
                "SELECT balance FROM credit_accounts WHERE key = $1", run["escrow_key"]
            )
            == 0
        )
        assert (
            await connection.fetchval(
                "SELECT kind FROM credit_transactions WHERE event_key = $1",
                f"cv-finish:{run['id']}",
            )
            == kind
        )
        assert (
            await connection.fetchval(
                "SELECT sum(amount) FROM credit_entries WHERE event_key = $1",
                f"cv-finish:{run['id']}",
            )
            == 0
        )

    # The preceding real ordinary run used one allowance; recovery released the
    # interrupted second ordinary claim. Lower the limit through persisted policy.
    start = await options()
    cost = start["credit_balance"] + 10
    await set_setting("monthly_limit", 1)
    await set_setting("extra_cv_adaptor_run_cost", cost)

    request = {"opportunity_id": str(opportunity_id), "key": str(uuid4())}
    confirmed = {**request, "confirmed_cost": cost}
    before_calls = len(calls)

    quote = await client.post("/cv-adaptations/preflight", json=request)
    assert quote.status_code == 200, quote.text
    assert quote.json() == {
        "outcome": "insufficient_credits",
        "remaining_runs": 0,
        "credit_balance": start["credit_balance"],
        "extra_run_cost": cost,
    }
    denied = await client.post("/cv-adaptations", json=confirmed)
    assert denied.status_code == 409, denied.text
    assert denied.json()["error"]["code"] == "insufficient_credits"
    assert await run_for(request) is None
    assert len(calls) == before_calls

    # Synthetic funding uses the real append-only ledger, not a balance UPDATE.
    async with connection.transaction():
        account = await user_account(connection, student_id)
        await post_transfer(
            connection,
            Transfer(f"test-funding:{student_id}", "profile_reward", "treasury", account, 2 * cost),
        )

    funded = start["credit_balance"] + 2 * cost
    quote = await client.post("/cv-adaptations/preflight", json=request)
    assert quote.status_code == 200, quote.text
    assert quote.json() == {
        "outcome": "confirmation_required",
        "remaining_runs": 0,
        "credit_balance": funded,
        "extra_run_cost": cost,
    }
    for unconfirmed in (request, {**request, "confirmed_cost": cost - 1}):
        denied = await client.post("/cv-adaptations", json=unconfirmed)
        assert denied.status_code == 409, denied.text
        assert denied.json()["error"]["code"] == "confirmation_required"
    assert await run_for(request) is None
    assert len(calls) == before_calls
    assert (await options())["credit_balance"] == funded

    ready = await client.post("/cv-adaptations/preflight", json=confirmed)
    assert ready.status_code == 200, ready.text
    assert ready.json()["outcome"] == "ready_paid"
    assert await run_for(request) is None

    success = await client.post("/cv-adaptations", json=confirmed)
    assert success.status_code == 201, success.text
    replay = await client.post("/cv-adaptations", json=confirmed)
    assert replay.status_code == 201, replay.text
    assert replay.json() == success.json()
    assert len(calls) == before_calls + 1
    charged = await run_for(request)
    assert charged["state"] == "succeeded"
    await assert_settlement(charged, "cv_charge")
    assert (await options())["credit_balance"] == funded - cost

    resource = f"/cv-adaptations/{success.json()['id']}"
    accepted = await client.patch(resource + "/suggestions/0", json={"decision": "accepted"})
    assert accepted.status_code == 200, accepted.text
    export = await client.get(resource + "/export")
    assert export.status_code == 200, export.text
    assert export.headers["content-type"].startswith("text/html")
    rejected = await client.patch(resource + "/suggestions/0", json={"decision": "rejected"})
    assert rejected.status_code == 200, rejected.text
    original = await client.get(resource + "/export")
    assert original.status_code == 200
    assert original.content == pdf
    assert (await options())["credit_balance"] == funded - cost

    # Once model dispatch is recorded, the runtime keeps the hold until the
    # bounded recovery lease expires, even for a provider error. Advance the
    # claim clock explicitly to exercise the real recovery worker without sleep.
    failure = {**confirmed, "key": str(uuid4())}
    fail_next.append(True)
    unavailable = await client.post("/cv-adaptations", json=failure)
    assert unavailable.status_code == 503, unavailable.text
    assert unavailable.json()["error"]["code"] == "adaptation_unavailable"
    assert len(calls) == before_calls + 2
    held = await run_for(failure)
    assert held["state"] == "reserved"
    assert (await options())["credit_balance"] == funded - 2 * cost
    await connection.execute(
        """UPDATE cv_adaptor_claims
           SET admitted_at = clock_timestamp() - interval '10 minutes',
               dispatched_at = clock_timestamp() - interval '9 minutes',
               lease_until = clock_timestamp() - interval '5 minutes'
           WHERE run_id = $1""",
        held["id"],
    )
    async with asyncio.timeout(10):
        for _ in range(100):
            failed = await run_for(failure)
            if failed["state"] == "failed":
                break
            await asyncio.sleep(0.1)
        else:
            pytest.fail("Paid failure was not refunded by recovery")
    await assert_settlement(failed, "cv_refund")
    assert (await options())["credit_balance"] == funded - cost
    assert not await connection.fetchval(
        "SELECT 1 FROM cv_adaptations WHERE credit_run_id = $1", failed["id"]
    )
    assert not await connection.fetchval(
        "SELECT 1 FROM cv_adaptor_claims WHERE run_id = $1", failed["id"]
    )
    repeated = await client.post("/cv-adaptations", json=failure)
    assert repeated.status_code == 409, repeated.text
    assert len(calls) == before_calls + 2
    assert (await options())["credit_balance"] == funded - cost
    assert (await options())["remaining_runs"] == 0

    await set_setting("ai_feature.cv_adaptor", False)
    disabled = {**confirmed, "key": str(uuid4())}
    unavailable = await client.post("/cv-adaptations", json=disabled)
    assert unavailable.status_code == 503, unavailable.text
    assert unavailable.json()["error"]["code"] == "switch_off"
    assert await run_for(disabled) is None
    assert len(calls) == before_calls + 2
    assert (await options())["credit_balance"] == funded - cost
