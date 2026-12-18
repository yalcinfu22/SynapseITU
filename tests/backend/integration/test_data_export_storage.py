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
from postgres import drop_database, new_database, query, requires_postgres, url

from app.auth.current_user import CurrentUser, authenticate
from app.auth.passwords import hash_password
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
        "INSERT INTO student_profiles (user_id, skills, preferences) VALUES ($1, $2, $3)",
        ids["ayse"],
        json.dumps(["Python", "Görüntü işleme"]),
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
    yield db, ids, hashed
    drop_database(db)


def export(db, user_id, role, password=PASSWORD):
    app = create_app(database_url=url(db))
    app.dependency_overrides[authenticate] = lambda: CurrentUser(user_id, role, True)
    with TestClient(app) as client:
        return client.post("/data-exports", json={"password": password})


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
    }
    assert json.loads(files["account.json"]) == {
        "name": "Ayse Person",
        "email": "ayse@itu.edu.tr",
        "role": "student",
        "institution": "İTÜ Bilgisayar",
        "email_verified_at": T0.isoformat(),
    }
    assert json.loads(files["profile.json"])["skills"] == ["Python", "Görüntü işleme"]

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
