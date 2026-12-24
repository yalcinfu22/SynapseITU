"""CV data export through the mounted route, migrated PostgreSQL and private storage."""

import base64
import io
import json
import zipfile
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from postgres import drop_database, export_data, new_database, query, requires_postgres, url
from pypdf import PdfWriter
from sqlalchemy import make_url

from app.auth.current_user import CurrentUser, authenticate
from app.auth.passwords import hash_password
from app.data_export.budget import budget, count_bytes
from app.db import Database, async_database_url, create_engine
from app.errors import ApiError
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_storage import STORAGE_ID_FILENAME, LocalPrivateCvStorage
from app.profiles.export import CvExporter
from app.profiles.runtime_config import ProfileRuntimeConfig

pytestmark = requires_postgres
PASSWORD = "synthetic export password"
POLICY = CvConsentPolicy(revision="cv-export-test", external_services=())


@pytest.fixture(scope="module")
def database():
    db = new_database()
    try:
        yield db
    finally:
        drop_database(db)


@pytest.fixture
def config(database, tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    marker = uuid4()
    (root / STORAGE_ID_FILENAME).write_text(str(marker), encoding="ascii")
    return ProfileRuntimeConfig(
        database_url=make_url(async_database_url(url(database))),
        storage_root=root,
        storage_id=marker,
        consent_policy=POLICY,
    )


def student(db):
    user_id = uuid4()
    query(
        db,
        "INSERT INTO users (id, email, name, password_hash, role, verified_at)"
        " VALUES ($1, $2, 'Test Student', $3, 'student', now())",
        user_id,
        f"{user_id}@itu.edu.tr",
        hash_password(PASSWORD),
    )
    query(db, "INSERT INTO student_profiles (user_id) VALUES ($1)", user_id)
    return CurrentUser(user_id, "student", True)


def add_cv(db, config, user, skill, *, version=POLICY.version, ready=True, **more):
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=400)
    writer.add_metadata({"/Title": skill})
    buffer = io.BytesIO()
    writer.write(buffer)
    pdf = buffer.getvalue()
    doc, key = uuid4(), uuid4()
    LocalPrivateCvStorage(config.storage_root, expected_storage_id=config.storage_id).store(
        key, pdf
    )
    query(
        db,
        "INSERT INTO cv_documents (id, user_id, storage_key, size_bytes, consent_version,"
        " consented_at, uploaded_at) VALUES ($1, $2, $3, $4, $5, now(), now())",
        doc,
        user.id,
        key,
        len(pdf),
        version,
    )
    query(
        db,
        "INSERT INTO cv_summaries (cv_document_id, status, summary) VALUES ($1, $2, $3)",
        doc,
        "ready" if ready else "pending",
        json.dumps({"skills": [skill], "interests": [], **more}) if ready else None,
    )
    return key, pdf


def download(db, user, config):
    app = create_app(database_url=url(db), profile_config=config, run_profile_workers=False)
    app.dependency_overrides[authenticate] = lambda: user
    query(db, "DELETE FROM data_export_jobs WHERE user_id = $1", user.id)
    with TestClient(app) as client:
        return export_data(client, PASSWORD, db)


def unpack(response):
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(
        io.BytesIO(base64.b64decode(response.json()["content_base64"]))
    ) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_only_the_current_students_original_and_summary_are_exported(database, config):
    first, second = student(database), student(database)
    # The paragraph and the inferred interests are data of the student too.
    more = {"highlights": "Python ile bir araç geliştirdi.", "inferred_interests": ["Robotics"]}
    key, pdf = add_cv(database, config, first, "Python", **more)
    other, _ = add_cv(
        database, config, second, "OtherPrivateSkill", highlights="OtherPrivateParagraph"
    )
    files = unpack(download(database, first, config))
    assert files["cv.pdf"] == pdf
    assert json.loads(files["cv_summary.json"]) == {"skills": ["Python"], "interests": [], **more}
    assert files["README.txt"].count(b"cv.pdf") == 2
    assert files["README.txt"].count(b"cv_summary.json") == 2
    assert b"WBS-3.1" not in files["README.txt"]
    readme = files["README.txt"].decode()
    assert "are AI-generated" in readme and "yapay zekâ üretti" in readme
    for private in (
        "OtherPrivateSkill",
        "OtherPrivateParagraph",
        str(key),
        key.hex,
        str(other),
        other.hex,
        str(second.id),
    ):
        assert private.encode() not in b"".join(files.values())


@pytest.mark.parametrize("role,verified", [("owner", True), ("student", False)])
def test_other_roles_and_unverified_accounts_cannot_download_a_cv(database, config, role, verified):
    user = student(database)
    add_cv(database, config, user, "Python")
    # The worker reads the role and the verification from the account when it builds the zip.
    query(
        database,
        "UPDATE users SET role = $2, verified_at = CASE WHEN $3 THEN verified_at END WHERE id = $1",
        user.id,
        role,
        verified,
    )
    files = unpack(download(database, CurrentUser(user.id, role, verified), config))
    assert "account.json" in files
    assert "cv.pdf" not in files and "cv_summary.json" not in files


def test_no_cv_needs_no_storage(database):
    files = unpack(download(database, student(database), None))
    assert "account.json" in files
    assert "cv.pdf" not in files and "cv_summary.json" not in files


@pytest.mark.parametrize("ready,version", [(False, POLICY.version), (True, "0" * 64)])
def test_pending_or_old_consent_exports_only_the_pdf(database, config, ready, version):
    user = student(database)
    _, pdf = add_cv(database, config, user, "Python", ready=ready, version=version)
    files = unpack(download(database, user, config))
    assert files["cv.pdf"] == pdf
    assert "cv_summary.json" not in files
    note = files["README.txt"].decode()
    assert "older consent" in note and "önceki onay" in note
    assert "Python" not in note


@pytest.mark.parametrize("failure", ["disabled", "missing", "short", "long"])
def test_unavailable_or_changed_file_aborts_the_archive(database, config, failure):
    user = student(database)
    key, pdf = add_cv(database, config, user, "Python")
    path = config.storage_root / f"{key.hex}.pdf"
    if failure == "disabled":
        config = None
    elif failure == "missing":
        path.unlink()
    else:
        path.write_bytes(pdf[:-1] if failure == "short" else pdf + b"x")
    response = download(database, user, config)
    # Never a partial zip: the job is tried three times and then fails (#253).
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "export_not_ready"
    assert "content_base64" not in response.text and key.hex not in response.text
    [job] = query(
        database,
        "SELECT state, attempt_count, content FROM data_export_jobs WHERE user_id = $1",
        user.id,
    )
    assert (job["state"], job["attempt_count"], job["content"]) == ("failed", 3, None)


async def test_pdf_uses_remaining_shared_budget_before_storage_access(database, config):
    user = student(database)
    _, pdf = add_cv(database, config, user, "Python")
    engine = create_engine(url(database))
    db = Database(engine)
    exporter = CvExporter(
        db, lambda: pytest.fail("Read over budget"), consent_version=POLICY.version
    )
    try:
        async with db.snapshot():
            with budget(len(pdf) + 200), pytest.raises(ApiError) as err:
                count_bytes(201)  # earlier files leave enough for the row but not the PDF
                await exporter.export(user)
        assert err.value.code == "export_too_large"
    finally:
        await engine.dispose()
