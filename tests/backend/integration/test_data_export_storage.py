"""The data export on PostgreSQL (#140): every exporter with a seeded student, a second student
in the same thread and the owner of the opportunity."""

import base64
import csv
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import drop_database, export_data, new_database, query, requires_postgres, url
from sqlalchemy import text

from app.applications import export as applications_export
from app.auth.current_user import CurrentUser, authenticate
from app.auth.passwords import hash_password
from app.boards import export as boards_export
from app.data_export.account import SqlCredentials
from app.data_export.service import DataExportService
from app.db import Database, create_engine
from app.errors import ApiError
from app.main import create_app

pytestmark = requires_postgres

PASSWORD = "correct horse battery"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def at(hours: int) -> datetime:
    return T0 + timedelta(hours=hours)


@pytest.fixture(scope="module")
def seeded():
    """Ayşe applies to Can's opportunity, writes a thread and reports Bora's reply. Bora
    replies, votes and reports Ayşe's thread. Each has a known e-mail and password hash."""
    db = new_database()
    ids = {
        name: uuid4()
        for name in (
            "itu",
            "ayse",
            "bora",
            "can",
            "opp",
            "board",
            "thread",
            "reply",
            "own_reply",
            "application",
            "closed",
            "other",
        )
    }
    hashed = hash_password(PASSWORD)
    run = lambda sql, *args: query(db, sql, *args)  # noqa: E731

    run("INSERT INTO institutions (id, name) VALUES ($1, 'İTÜ Bilgisayar')", ids["itu"])
    for name, role, email in (
        ("ayse", "student", "ayse@itu.edu.tr"),
        ("bora", "student", "bora.secret@itu.edu.tr"),
        ("can", "owner", "can.owner@itu.edu.tr"),
    ):
        run(
            "INSERT INTO users (id, email, name, password_hash, role, institution_id, verified_at)"
            " VALUES ($1, $2, $3, $4, $5, $6, $7)",
            ids[name],
            email,
            f"{name.title()} Person",
            hashed,
            role,
            ids["itu"],
            T0,
        )
    run(
        "INSERT INTO student_profiles (user_id, skills, languages, preferences)"
        " VALUES ($1, $2, $3, $4)",
        ids["ayse"],
        json.dumps(["Python", "Görüntü işleme"]),
        json.dumps([{"code": "en", "level": "B2"}]),
        json.dumps({"remote": True}),
    )
    run(
        "INSERT INTO opportunities (id, owner_id, institution_id, title, description, deadline,"
        " status, created_at, updated_at, published_at)"
        " VALUES ($1, $2, $3, 'Görüntü işleme asistanı', 'Lab work', $4, 'open', $5, $5, $5)",
        ids["opp"],
        ids["can"],
        ids["itu"],
        at(24 * 40),
        at(0),
    )
    run(
        "INSERT INTO opportunity_requirements (id, opportunity_id, position, rule_type, threshold,"
        " must_have, weight) VALUES ($1, $2, 0, 'skill', $3, true, 1)",
        uuid4(),
        ids["opp"],
        json.dumps({"skill": "Python"}),
    )
    run(
        "INSERT INTO applications (id, opportunity_id, student_id, status, created_at, updated_at)"
        " VALUES ($1, $2, $3, 'under_review', $4, $5)",
        ids["application"],
        ids["opp"],
        ids["ayse"],
        at(1),
        at(2),
    )
    run(
        "INSERT INTO application_events (id, application_id, actor_id, previous_status,"
        " new_status, occurred_at) VALUES ($1, $2, $3, NULL, 'submitted', $4),"
        " ($5, $2, $6, 'submitted', 'under_review', $7)",
        uuid4(),
        ids["application"],
        ids["ayse"],
        at(1),
        uuid4(),
        ids["can"],
        at(2),
    )
    run(
        "INSERT INTO interest_requests (id, opportunity_id, student_id, owner_id, initiator,"
        " message, status, created_at, updated_at, decided_at)"
        " VALUES ($1, $2, $3, $4, 'owner', 'Profiliniz çok uygun', 'accepted', $5, $6, $6)",
        uuid4(),
        ids["opp"],
        ids["ayse"],
        ids["can"],
        at(3),
        at(4),
    )
    run(
        "INSERT INTO group_boards (id, scope, opportunity_id) VALUES ($1, 'opportunity', $2)",
        ids["board"],
        ids["opp"],
    )
    run(
        "INSERT INTO posts (id, board_id, author_id, author_role, kind, question_state, title,"
        " body, created_at, updated_at)"
        " VALUES ($1, $2, $3, 'student', 'question', 'open', 'Mülakat ne zaman?', 'Bilen var mı?',"
        " $4, $4)",
        ids["thread"],
        ids["board"],
        ids["ayse"],
        at(5),
    )
    for post, author, body, hours in (
        ("reply", "bora", "Bora's private reply text", 6),
        ("own_reply", "ayse", "Teşekkürler!", 7),
    ):
        run(
            "INSERT INTO posts (id, board_id, author_id, author_role, parent_id, kind, body,"
            " created_at, updated_at) VALUES ($1, $2, $3, 'student', $4, 'reply', $5, $6, $6)",
            ids[post],
            ids["board"],
            ids[author],
            ids["thread"],
            body,
            at(hours),
        )
    run(
        "INSERT INTO post_votes (post_id, voter_id, value) VALUES ($1, $2, 1)",
        ids["reply"],
        ids["ayse"],
    )
    run(
        "INSERT INTO post_votes (post_id, voter_id, value) VALUES ($1, $2, -1)",
        ids["thread"],
        ids["bora"],
    )
    run(
        "INSERT INTO memberships (id, user_id, opportunity_id, start_date) VALUES ($1, $2, $3, $4)",
        uuid4(),
        ids["ayse"],
        ids["opp"],
        T0.date(),
    )
    run(
        "INSERT INTO reports (id, reporter_id, post_id, reason, created_at)"
        " VALUES ($1, $2, $3, 'Ayşe reports spam', $4), ($5, $6, $7, 'Bora reports Ayşe', $4)",
        uuid4(),
        ids["ayse"],
        ids["reply"],
        at(8),
        uuid4(),
        ids["bora"],
        ids["thread"],
    )
    # Ayşe hid an opportunity that is closed now; Bora hid another one.
    for opportunity, title, status, student, hours in (
        ("closed", "Kapanan staj", "closed", "ayse", 9),
        ("other", "Bora's hidden notice", "open", "bora", 10),
    ):
        run(
            "INSERT INTO opportunities (id, institution_id, title, description, deadline, status,"
            " published_at) VALUES ($1, $2, $3, 'Lab work', $4, $5, $6)",
            ids[opportunity],
            ids["itu"],
            title,
            at(24 * 40),
            status,
            at(0),
        )
        run(
            "INSERT INTO hidden_opportunities (student_id, opportunity_id, created_at)"
            " VALUES ($1, $2, $3)",
            ids[student],
            ids[opportunity],
            at(hours),
        )
    yield db, ids, hashed
    drop_database(db)


def export(db, user_id, role, password=PASSWORD):
    app = create_app(database_url=url(db))
    app.dependency_overrides[authenticate] = lambda: CurrentUser(user_id, role, True)
    query(db, "DELETE FROM data_export_jobs WHERE user_id = $1", user_id)
    with TestClient(app) as client:
        return export_data(client, password, db)


def files_of(resp) -> dict[str, str]:
    assert resp.status_code == 200, resp.text
    raw = base64.b64decode(resp.json()["content_base64"])
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {n: archive.read(n).decode("utf-8-sig") for n in archive.namelist()}


def test_a_student_gets_every_area_with_own_data(seeded):
    db, ids, _ = seeded
    files = files_of(export(db, ids["ayse"], "student"))

    assert set(files) == {
        "README.txt",
        "account.json",
        "profile.json",
        "applications.json",
        "applications.csv",
        "application_history.csv",
        "interest_requests.json",
        "interest_requests.csv",
        "board_posts.json",
        "board_posts.csv",
        "board_votes.json",
        "board_votes.csv",
        "board_memberships.json",
        "board_memberships.csv",
        "reports.json",
        "reports.csv",
        "hidden_opportunities.json",
        "hidden_opportunities.csv",
    }
    assert json.loads(files["account.json"]) == {
        "name": "Ayse Person",
        "email": "ayse@itu.edu.tr",
        "role": "student",
        "institution": "İTÜ Bilgisayar",
        "email_verified_at": T0.isoformat(),
    }
    assert json.loads(files["profile.json"])["skills"] == ["Python", "Görüntü işleme"]
    assert json.loads(files["profile.json"])["languages"] == [{"code": "en", "level": "B2"}]

    [application] = json.loads(files["applications.json"])
    assert application["opportunity"] == "Görüntü işleme asistanı"
    assert application["status"] == "under_review"
    assert [(h["new_status"], h["changed_by"]) for h in application["history"]] == [
        ("submitted", "you"),
        ("under_review", "opportunity owner"),
    ]
    history = list(csv.DictReader(io.StringIO(files["application_history.csv"])))
    assert [h["opportunity"] for h in history] == ["Görüntü işleme asistanı"] * 2

    [interest] = json.loads(files["interest_requests.json"])
    assert interest | {"sent_at": None, "decided_at": None} == {
        "opportunity": "Görüntü işleme asistanı",
        "your_side": "student",
        "sent_by": "the other person",
        "message": "Profiliniz çok uygun",
        "status": "accepted",
        "sent_at": None,
        "decided_at": None,
    }

    posts = json.loads(files["board_posts.json"])
    assert [(p["kind"], p["thread_title"], p["body"], p["link"]) for p in posts] == [
        ("question", "Mülakat ne zaman?", "Bilen var mı?", f"/posts/{ids['thread']}"),
        (
            "reply",
            "Mülakat ne zaman?",
            "Teşekkürler!",
            f"/posts/{ids['thread']}#post-{ids['own_reply']}",
        ),
    ]
    assert {p["board"] for p in posts} == {"opportunity: Görüntü işleme asistanı"}
    [vote] = json.loads(files["board_votes.json"])
    assert (vote["vote"], vote["kind"], vote["link"]) == (
        "up",
        "reply",
        f"/posts/{ids['thread']}#post-{ids['reply']}",
    )
    [member] = json.loads(files["board_memberships.json"])
    assert member["member_of"] == "opportunity: Görüntü işleme asistanı"
    [report] = json.loads(files["reports.json"])
    assert (report["reported"], report["reason"], report["status"]) == (
        "post",
        "Ayşe reports spam",
        "open",
    )


def test_the_zip_has_no_secret_and_nothing_about_another_person(seeded):
    db, ids, hashed = seeded
    files = files_of(export(db, ids["ayse"], "student"))
    everything = "\n".join(files.values())

    assert hashed not in everything and "$argon2id$" not in everything
    for other in ("bora.secret@itu.edu.tr", "Bora Person", "can.owner@itu.edu.tr", "Can Person"):
        assert other not in everything
    # Bora's reply is named only by its thread and link; his report about Ayşe stays hidden.
    assert "Bora's private reply text" not in everything
    assert "Bora reports Ayşe" not in everything
    for other_id in (ids["bora"], ids["can"]):
        assert str(other_id) not in everything


def test_the_hidden_opportunities_are_only_the_students_own(seeded):
    db, ids, _ = seeded
    files = files_of(export(db, ids["ayse"], "student"))

    # The closed opportunity stays in the list, by its title and without an id.
    row = {"opportunity": "Kapanan staj", "institution": "İTÜ Bilgisayar"}
    row["hidden_at"] = at(9).isoformat()
    assert json.loads(files["hidden_opportunities.json"]) == [row]
    assert list(csv.DictReader(io.StringIO(files["hidden_opportunities.csv"]))) == [row]
    everything = "\n".join(files.values())
    assert "Bora's hidden notice" not in everything
    assert str(ids["closed"]) not in everything

    # A deleted opportunity takes its mark with it: Bora has no such file any more.
    assert "hidden_opportunities.json" in files_of(export(db, ids["bora"], "student"))
    query(db, "DELETE FROM opportunities WHERE id = $1", ids["other"])
    left = files_of(export(db, ids["bora"], "student"))
    assert not [name for name in left if name.startswith("hidden_opportunities")]


def test_an_owner_gets_the_opportunities_and_not_the_applicants(seeded):
    db, ids, _ = seeded
    files = files_of(export(db, ids["can"], "owner"))

    assert set(files) == {
        "README.txt",
        "account.json",
        "opportunities.json",
        "opportunities.csv",
        "interest_requests.json",
        "interest_requests.csv",
    }
    [opportunity] = json.loads(files["opportunities.json"])
    assert opportunity["title"] == "Görüntü işleme asistanı"
    assert opportunity["requirements"] == [
        {"rule_type": "skill", "threshold": {"skill": "Python"}, "must_have": True, "weight": 1.0}
    ]
    [interest] = json.loads(files["interest_requests.json"])
    assert (interest["your_side"], interest["sent_by"]) == ("opportunity owner", "you")
    everything = "\n".join(files.values())
    assert "ayse@itu.edu.tr" not in everything and "Ayse Person" not in everything


def test_a_wrong_password_is_refused_on_postgresql(seeded):
    db, ids, _ = seeded
    resp = export(db, ids["ayse"], "student", password="not my password")
    assert (resp.status_code, resp.json()["error"]["code"]) == (422, "invalid_password")


def test_a_deleted_account_cannot_export(seeded):
    db, _, _ = seeded
    resp = export(db, uuid4(), "student")
    assert (resp.status_code, resp.json()["error"]["code"]) == (401, "not_authenticated")


# --- One snapshot and a budget while reading (second review of #183) ---


async def test_the_snapshot_is_read_only_repeatable_and_does_not_change_other_transactions(seeded):
    db, _, _ = seeded
    engine = create_engine(url(db))
    database = Database(engine)
    try:
        async with database.snapshot():
            session = database.session()
            assert await session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
            assert await session.scalar(text("SHOW transaction_read_only")) == "on"
            with pytest.raises(RuntimeError):
                async with database.snapshot():
                    pass
        async with database.transaction():  # the same pooled connection is back to normal
            session = database.session()
            assert await session.scalar(text("SHOW transaction_isolation")) == "read committed"
            assert await session.scalar(text("SHOW transaction_read_only")) == "off"
    finally:
        await engine.dispose()


async def test_an_application_saved_during_the_export_is_not_seen_half(seeded, monkeypatch):
    """Between the read of the applications and of their history, another request saves an
    application and its first event. With READ COMMITTED the history had an application that
    the first read had not seen (KeyError, then 503). The snapshot sees neither of them."""
    db, ids, hashed = seeded
    deniz, application = uuid4(), uuid4()
    query(
        db,
        "INSERT INTO users (id, email, name, password_hash, role, institution_id, verified_at)"
        " VALUES ($1, 'deniz@itu.edu.tr', 'Deniz Person', $2, 'student', $3, $4)",
        deniz,
        hashed,
        ids["itu"],
        T0,
    )
    real = applications_export.read_rows
    reads = []

    async def save_between(session, statement, params):
        rows = await real(session, statement, params)
        reads.append(statement)
        if len(reads) == 1:  # after the applications, before their history
            query(
                db,
                "INSERT INTO applications (id, opportunity_id, student_id, status, created_at,"
                " updated_at) VALUES ($1, $2, $3, 'submitted', $4, $4)",
                application,
                ids["opp"],
                deniz,
                at(9),
            )
            query(
                db,
                "INSERT INTO application_events (id, application_id, actor_id, previous_status,"
                " new_status, occurred_at) VALUES ($1, $2, $3, NULL, 'submitted', $4)",
                uuid4(),
                application,
                deniz,
                at(9),
            )
        return rows

    monkeypatch.setattr(applications_export, "read_rows", save_between)
    engine = create_engine(url(db))
    database = Database(engine)
    try:
        service = DataExportService(
            SqlCredentials(database),
            [applications_export.ApplicationsExporter(database)],
            transaction=database.snapshot,
        )
        archive = await service.build(CurrentUser(deniz, "student", True))
    finally:
        await engine.dispose()
        query(db, "DELETE FROM application_events WHERE application_id = $1", application)
        query(db, "DELETE FROM applications WHERE id = $1", application)
        query(db, "DELETE FROM users WHERE id = $1", deniz)

    assert len(reads) == 3
    with zipfile.ZipFile(io.BytesIO(archive.content)) as files:
        names = files.namelist()
    # The export shows the moment it started: Deniz had no application yet.
    assert "applications.json" not in names
    assert "application_history.csv" not in names


async def test_a_large_export_stops_while_its_first_rows_are_read(seeded, monkeypatch):
    db, ids, _ = seeded
    real = boards_export.read_rows
    reads = []

    async def counted(session, statement, params):
        reads.append(statement)
        return await real(session, statement, params)

    monkeypatch.setattr(boards_export, "read_rows", counted)

    class Later:
        calls = 0

        async def export(self, user):
            Later.calls += 1
            return []

    engine = create_engine(url(db))
    database = Database(engine)
    try:
        service = DataExportService(
            SqlCredentials(database),
            [boards_export.BoardsExporter(database), Later()],
            transaction=database.snapshot,
            max_content_bytes=10,
        )
        with pytest.raises(ApiError) as err:
            await service.build(CurrentUser(ids["ayse"], "student", True))
    finally:
        await engine.dispose()
    assert (err.value.status, err.value.code) == (503, "export_too_large")
    assert len(reads) == 1  # the posts query passed the budget: votes, memberships and
    assert Later.calls == 0  # reports were never read, and no later module ran
