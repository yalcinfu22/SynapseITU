"""Interest requests through authenticated HTTP, the shared worker and PostgreSQL."""

import asyncio
from secrets import token_bytes
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from postgres import alembic, drop_database, new_database, query, requires_postgres, url
from test_admin_runtime import ORIGIN, account, login
from test_application_storage import published

from app import delivery_worker
from app.auth.browser import CookieTransport
from app.auth.current_user import CurrentUser
from app.auth.runtime import AuthSettings
from app.auth.tokens import AccessTokenConfig
from app.db import create_engine, session_factory
from app.main import create_app
from app.notifications.events import InterestEvent
from app.outbox import enqueue_notification

pytestmark = requires_postgres


@pytest.fixture
def database():
    name = new_database(None)
    try:
        alembic(name, "upgrade", "head")
        yield name
    finally:
        drop_database(name)


@pytest.fixture
async def runtime(database):
    owner, owner_email = account(database, "owner")
    student, student_email = account(database, "student")
    _, outsider_email = account(database, "student")
    institution = uuid4()
    query(database, "INSERT INTO institutions(id,name) VALUES ($1,'Synthetic')", institution)
    app = create_app(
        database_url=url(database),
        notification_delivery=True,
        auth=AuthSettings(
            AccessTokenConfig(token_bytes(32), "interest-test", "interest-test"),
            CookieTransport(ORIGIN),
        ),
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False), base_url=ORIGIN
        ) as client,
    ):
        opportunity = await published(
            app.state.opportunity_service, CurrentUser(owner, "owner", True), institution
        )
        headers = {
            "owner": await login(client, owner_email),
            "student": await login(client, student_email),
            "outsider": await login(client, outsider_email),
        }
        yield client, headers, student, f"/opportunities/{opportunity.id}/interest-requests"


def check(response, status):
    assert response.status_code == status, response.text
    return response.json()


async def drain(database):
    env = {delivery_worker.ENABLE_ENV: "enabled", "DATABASE_URL": url(database)}
    assert await asyncio.gather(*(delivery_worker.main(("--once",), env) for _ in range(2))) == [
        0,
        0,
    ]


async def inbox(client, headers):
    return check(await client.get("/notifications", headers=headers), 200)["items"]


@pytest.mark.parametrize(
    ("initiator", "decision"),
    [
        ("student", "accepted"),
        ("owner", "declined"),
        ("student", "withdrawn"),
        ("owner", "withdrawn"),
    ],
)
async def test_request_and_decision_reach_only_the_intended_inbox(
    database, runtime, initiator, decision
):
    client, headers, student, submit_path = runtime
    receiver = "student" if initiator == "owner" else "owner"
    body = {"message": "Synthetic private request"}
    if initiator == "owner":
        body["student_id"] = str(student)

    created = check(await client.post(submit_path, headers=headers[initiator], json=body), 201)
    duplicate = check(await client.post(submit_path, headers=headers[initiator], json=body), 200)
    request_id = created["id"]
    assert duplicate["id"] == request_id
    path = f"/interest-requests/{request_id}"
    decision_path = f"{path}/decision"
    actor = initiator if decision == "withdrawn" else receiver
    wrong_actor = receiver if actor == initiator else initiator
    for attempted_by, status in (("outsider", 404), (wrong_actor, 403)):
        check(
            await client.post(
                decision_path, headers=headers[attempted_by], json={"decision": decision}
            ),
            status,
        )
    assert (await client.get(path, headers=headers["outsider"])).status_code == 404
    assert query(database, "SELECT status FROM interest_requests")[0][0] == "pending"
    assert query(database, "SELECT count(*) FROM outbox_events")[0][0] == 1
    assert body["message"] not in query(database, "SELECT payload::text FROM outbox_events")[0][0]

    await drain(database)
    assert (await client.get("/notifications")).status_code == 401
    (sent,) = await inbox(client, headers[receiver])
    assert (sent["kind"], sent["target"]) == (
        "interest_sent",
        {"kind": "interest_request", "id": request_id},
    )
    assert not await inbox(client, headers[initiator])
    assert not await inbox(client, headers["outsider"])
    assert (
        await client.put(f"/notifications/{sent['id']}/read", headers=headers["outsider"])
    ).status_code == 404
    assert (
        check(await client.get("/notifications/unread-count", headers=headers[receiver]), 200)[
            "count"
        ]
        == 1
    )
    assert (
        await client.put(f"/notifications/{sent['id']}/read", headers=headers[receiver])
    ).status_code == 200

    check(
        await client.post(decision_path, headers=headers[actor], json={"decision": decision}), 200
    )
    check(
        await client.post(decision_path, headers=headers[actor], json={"decision": decision}), 409
    )
    await drain(database)
    recipient = receiver if decision == "withdrawn" else initiator
    other = initiator if recipient == receiver else receiver
    notices = await inbox(client, headers[recipient])
    assert [notice["kind"] for notice in notices] == (
        [f"interest_{decision}", "interest_sent"]
        if recipient == receiver
        else [f"interest_{decision}"]
    )
    assert notices[0]["target"] == {"kind": "interest_request", "id": request_id}
    assert [notice["kind"] for notice in await inbox(client, headers[other])] == (
        [] if recipient == receiver else ["interest_sent"]
    )
    assert not await inbox(client, headers["outsider"])
    assert (
        query(database, "SELECT count(*) FROM notification_receipts WHERE outcome='created'")[0][0]
        == 2
    )
    assert (
        query(
            database,
            "SELECT count(*) FROM outbox_events WHERE outcome='created' AND attempt_count=1",
        )[0][0]
        == 2
    )


async def test_disabled_interest_preference_survives_replay_after_reenable(database, runtime):
    client, headers, student, path = runtime
    preferences = "/notifications/preferences/interest_requests"
    request = check(
        await client.post(
            path,
            headers=headers["owner"],
            json={"student_id": str(student), "message": "Synthetic"},
        ),
        201,
    )
    check(await client.put(preferences, headers=headers["student"], json={"enabled": False}), 200)
    await drain(database)
    assert not await inbox(client, headers["student"])
    assert query(database, "SELECT outcome FROM notification_receipts")[0][0] == "disabled"

    check(await client.put(preferences, headers=headers["student"], json={"enabled": True}), 200)
    event = InterestEvent(recipient_id=student, request_id=UUID(request["id"]), phase="sent")
    engine = create_engine(url(database))
    try:
        async with session_factory(engine).begin() as db:
            await enqueue_notification(db, "interest.changed", event.model_dump_json())
    finally:
        await engine.dispose()
    await drain(database)
    assert not await inbox(client, headers["student"])
    assert query(database, "SELECT outcome FROM outbox_events")[0][0] == "disabled"
    assert query(database, "SELECT count(*) FROM outbox_events")[0][0] == 1


async def test_interest_enqueue_failure_rolls_back_send_and_decision(database, runtime):
    client, headers, _, path = runtime
    body = {"message": "Synthetic"}
    check(await client.post(path, json=body), 401)
    check(
        await client.post(
            path, headers=headers["owner"], json={**body, "student_id": str(uuid4())}
        ),
        404,
    )
    assert query(database, "SELECT count(*) FROM outbox_events")[0][0] == 0
    reject = "ALTER TABLE outbox_events ADD CONSTRAINT reject_interest CHECK (topic <> 'interest.changed')"
    query(database, reject)
    check(await client.post(path, headers=headers["student"], json=body), 500)
    assert query(database, "SELECT count(*) FROM interest_requests")[0][0] == 0
    assert query(database, "SELECT count(*) FROM outbox_events")[0][0] == 0

    query(database, "ALTER TABLE outbox_events DROP CONSTRAINT reject_interest")
    request = check(await client.post(path, headers=headers["student"], json=body), 201)
    query(database, reject + " NOT VALID")
    decision = f"/interest-requests/{request['id']}/decision"
    check(await client.post(decision, headers=headers["owner"], json={"decision": "accepted"}), 500)
    assert tuple(query(database, "SELECT status, decided_at FROM interest_requests")[0]) == (
        "pending",
        None,
    )
    assert query(database, "SELECT count(*) FROM outbox_events")[0][0] == 1
