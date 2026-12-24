"""The data export service, its zip file and its routes (#140; background job of #253)."""

import base64
import csv
import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.auth.current_user import CurrentUser, authenticate
from app.auth.passwords import hash_password
from app.data_export.archive import (
    PENDING_AREAS,
    Description,
    csv_file,
    json_file,
    list_files,
)
from app.data_export.budget import budget, read_rows
from app.data_export.jobs import AccountGone, ExportJob, StoredFile
from app.data_export.service import DataExportService
from app.errors import ApiError
from app.main import create_app

NOW = datetime(2026, 12, 18, 20, 15, tzinfo=UTC)
PASSWORD = "correct horse battery"
HASH = hash_password(PASSWORD)
USER = CurrentUser(id=uuid4(), role="student", verified=True)
DESC = Description("Türkçe açıklama", "English description")


class Credentials:
    def __init__(self, stored=HASH):
        self.stored = stored
        self.calls = 0

    async def password_hash(self, user_id):
        self.calls += 1
        return self.stored


class Exporter:
    def __init__(self, *files, fail=None):
        self.files = list(files)
        self.fail = fail
        self.calls = []

    async def export(self, user):
        self.calls.append(user)
        if self.fail:
            raise self.fail
        return self.files


class Jobs:
    """The job store in memory: the last job of each user, and the stored files."""

    def __init__(self):
        self.last: dict = {}
        self.files: dict = {}
        self.gone = False
        self.block_on_start = False

    async def latest(self, user_id):
        return self.last.get(user_id)

    async def blocking(self, user_id):
        job = self.last.get(user_id)
        return job

    async def start(self, user_id):
        if self.gone:
            raise AccountGone
        if self.block_on_start or await self.blocking(user_id) is not None:
            return None
        job = ExportJob(uuid4(), "preparing", NOW)
        self.last[user_id] = job
        return job

    async def download(self, user_id, job_id):
        return self.files.get((user_id, job_id))


def service(*exporters, credentials=None, transaction=None, jobs=None):
    kwargs = {"transaction": transaction} if transaction else {}
    return DataExportService(
        credentials or Credentials(),
        exporters,
        jobs=Jobs() if jobs is None else jobs,
        clock=lambda: NOW,
        **kwargs,
    )


def unzip(content: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


async def test_the_zip_has_a_readme_and_the_files_of_every_exporter():
    account = json_file("account.json", {"email": "ayse@itu.edu.tr"}, DESC)
    posts = list_files("board_posts", [{"body": "Merhaba"}], DESC)
    archive = await service(Exporter(account), Exporter(*posts)).build(USER)

    assert archive.filename == "synapseitu-data-2026-12-18.zip"
    files = unzip(archive.content)
    assert set(files) == {"README.txt", "account.json", "board_posts.json", "board_posts.csv"}
    assert json.loads(files["account.json"]) == {"email": "ayse@itu.edu.tr"}

    readme = files["README.txt"].decode()
    assert "2026-12-18T20:15:00+00:00" in readme
    assert "TÜRKÇE" in readme and "ENGLISH" in readme
    for name in ("account.json", "board_posts.json", "board_posts.csv"):
        assert f"- {name}: Türkçe açıklama" in readme
        assert f"- {name}: English description" in readme
    # Areas without an exporter are named, in both languages.
    for area in PENDING_AREAS:
        assert area.tr in readme and area.en in readme


async def test_a_wrong_password_starts_nothing():
    jobs = Jobs()
    with pytest.raises(ApiError) as error:
        await service(Exporter(), jobs=jobs).start(USER, "wrong password!")
    assert (error.value.status, error.value.code) == (422, "invalid_password")
    assert [f.field for f in error.value.fields] == ["password"]
    assert jobs.last == {}


async def test_a_deleted_account_is_logged_out():
    with pytest.raises(ApiError) as error:
        await service(Exporter(), credentials=Credentials(None)).start(USER, PASSWORD)
    assert (error.value.status, error.value.code) == (401, "not_authenticated")
    jobs = Jobs()
    jobs.gone = True  # deleted between the password check and the start
    with pytest.raises(ApiError) as error:
        await service(Exporter(), jobs=jobs).start(USER, PASSWORD)
    assert (error.value.status, error.value.code) == (401, "not_authenticated")


async def test_a_failing_exporter_raises_and_gives_no_zip():
    first = Exporter(json_file("account.json", {}, DESC))
    failing = Exporter(fail=RuntimeError("private diagnostic"))
    with pytest.raises(RuntimeError):
        await service(first, failing).build(USER)


async def test_every_exporter_runs_in_one_transaction():
    events = []

    class Transaction:
        async def __aenter__(self):
            events.append("begin")

        async def __aexit__(self, *exc):
            events.append("end")

    class Recording(Exporter):
        async def export(self, user):
            events.append("export")
            return []

    await service(Recording(), Recording(), transaction=Transaction).build(USER)
    assert events == ["begin", "export", "export", "end"]


async def test_two_exporters_cannot_write_the_same_file():
    same = json_file("account.json", {}, DESC)
    with pytest.raises(RuntimeError):
        await service(Exporter(same), Exporter(same)).build(USER)


def test_files_are_readable_dates_ids_nested_values_and_turkish_letters():
    when, owner = datetime(2026, 12, 1, 9, 30, tzinfo=UTC), uuid4()
    rows = [
        {
            "title": "Görüntü işleme",
            "deadline": date(2027, 1, 15),
            "owner": owner,
            "requirements": [{"skill": "Python"}],
            "message": None,
        },
        {"title": "NLP", "deadline": when, "owner": owner, "requirements": [], "message": "Selam"},
    ]
    json_part, csv_part = list_files("opportunities", rows, DESC)

    data = json.loads(json_part.content)
    assert data[0]["deadline"] == "2027-01-15" and data[1]["deadline"] == when.isoformat()
    assert data[0]["owner"] == str(owner) and data[0]["requirements"] == [{"skill": "Python"}]

    assert csv_part.content.startswith(b"\xef\xbb\xbf")  # spreadsheets read Turkish letters
    table = list(csv.DictReader(io.StringIO(csv_part.content.decode("utf-8-sig"))))
    assert table[0]["title"] == "Görüntü işleme"
    assert json.loads(table[0]["requirements"]) == [{"skill": "Python"}]
    assert table[0]["message"] == "" and table[1]["message"] == "Selam"


def test_an_empty_list_gives_no_file():
    assert list_files("board_votes", [], DESC) == []
    assert csv_file("x.csv", [], DESC).content == "\ufeff\n".encode()


# --- The routes ---


class Route:
    def __init__(self, export_service=None, user: CurrentUser | None = USER):
        self.app = create_app(data_export_service=export_service)
        self.app.dependency_overrides[authenticate] = lambda: user
        self.client = TestClient(self.app)

    def post(self, body):
        return self.client.post("/data-exports", json=body)


def test_the_start_answers_202_with_a_job_in_preparation_and_is_not_cached():
    exporter = Exporter(json_file("account.json", {"name": "Ayşe"}, DESC))
    jobs = Jobs()
    resp = Route(service(exporter, jobs=jobs)).post({"password": PASSWORD})

    assert resp.status_code == 202, resp.text
    assert resp.headers["cache-control"] == "no-store"
    body = resp.json()
    assert body["state"] == "preparing"
    assert body["id"] == str(jobs.last[USER.id].id)
    assert datetime.fromisoformat(body["next_export_at"]) == NOW + timedelta(hours=24)
    assert body["expires_at"] is None
    assert exporter.calls == []  # the worker builds the zip, not the request


@pytest.mark.parametrize("role", ["student", "owner", "admin"])
def test_every_logged_in_role_can_export(role):
    user = CurrentUser(id=uuid4(), role=role, verified=False)
    assert Route(service(Exporter()), user).post({"password": PASSWORD}).status_code == 202


def test_a_visitor_and_a_suspended_account_are_refused():
    resp = Route(service(Exporter()), None).post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (401, "not_authenticated")
    suspended = CurrentUser(id=uuid4(), role="student", verified=True, suspended=True)
    resp = Route(service(Exporter()), suspended).post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, "account_suspended")


def test_a_wrong_or_missing_password_is_a_422():
    resp = Route(service(Exporter())).post({"password": "wrong password!"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "invalid_password"
    assert "wrong password" not in resp.text
    resp = Route(service(Exporter())).post({})
    assert (resp.status_code, resp.json()["error"]["code"]) == (422, "validation_failed")


def test_without_storage_the_routes_are_not_configured():
    route = Route(None)
    resp = route.post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (503, "not_configured")
    resp = route.client.get("/data-exports/latest")
    assert (resp.status_code, resp.json()["error"]["code"]) == (503, "not_configured")
    resp = route.client.get(f"/data-exports/{uuid4()}/file")
    assert (resp.status_code, resp.json()["error"]["code"]) == (503, "not_configured")


async def test_a_user_without_data_still_gets_the_readme():
    files = unzip((await service(Exporter()).build(USER)).content)
    assert set(files) == {"README.txt"}
    assert "Files:\n-\n" in files["README.txt"].decode()


def test_the_latest_export_is_null_before_the_first_one():
    route = Route(service(Exporter()))
    resp = route.client.get("/data-exports/latest")
    assert resp.status_code == 200 and resp.json() is None
    route.post({"password": PASSWORD})
    assert route.client.get("/data-exports/latest").json()["state"] == "preparing"


def test_a_ready_export_shows_until_when_it_can_be_downloaded():
    jobs = Jobs()
    expires = NOW + timedelta(hours=25)
    jobs.last[USER.id] = ExportJob(uuid4(), "ready", NOW, NOW + timedelta(hours=1), expires)
    body = Route(service(Exporter(), jobs=jobs)).client.get("/data-exports/latest").json()
    assert body["state"] == "ready"
    assert datetime.fromisoformat(body["expires_at"]) == expires


def test_a_failed_export_also_makes_the_user_wait_24_hours():
    jobs = Jobs()
    jobs.last[USER.id] = ExportJob(uuid4(), "failed", NOW, NOW)
    route = Route(service(Exporter(), jobs=jobs))
    body = route.client.get("/data-exports/latest").json()
    assert datetime.fromisoformat(body["next_export_at"]) == NOW + timedelta(hours=24)
    resp = route.post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (429, "export_rate_limited")


def test_the_file_is_given_only_to_its_user():
    jobs = Jobs()
    job_id = uuid4()
    content = b"PK zip bytes"
    jobs.files[(USER.id, job_id)] = StoredFile("ready", "synapseitu-data-2026-12-18.zip", content)

    resp = Route(service(Exporter(), jobs=jobs)).client.get(f"/data-exports/{job_id}/file")
    assert resp.status_code == 200, resp.text
    assert resp.headers["cache-control"] == "no-store"
    body = resp.json()
    assert body["filename"] == "synapseitu-data-2026-12-18.zip"
    assert base64.b64decode(body["content_base64"]) == content

    other = CurrentUser(id=uuid4(), role="student", verified=True)
    resp = Route(service(Exporter(), jobs=jobs), other).client.get(f"/data-exports/{job_id}/file")
    assert (resp.status_code, resp.json()["error"]["code"]) == (404, "export_not_found")
    resp = Route(service(Exporter(), jobs=jobs), None).client.get(f"/data-exports/{job_id}/file")
    assert resp.status_code == 401


@pytest.mark.parametrize(
    ("state", "status", "code"),
    [
        ("expired", 410, "export_expired"),
        ("preparing", 409, "export_not_ready"),
        ("failed", 409, "export_not_ready"),
    ],
)
def test_a_file_that_is_not_ready_or_expired_is_not_given(state, status, code):
    jobs = Jobs()
    job_id = uuid4()
    jobs.files[(USER.id, job_id)] = StoredFile(state)
    resp = Route(service(Exporter(), jobs=jobs)).client.get(f"/data-exports/{job_id}/file")
    assert (resp.status_code, resp.json()["error"]["code"]) == (status, code)


# --- Review of #183: formula cells and the size limit ---


@pytest.mark.parametrize(
    "text",
    [
        '=HYPERLINK("http://evil.example","Click")',
        "+1+1",
        "-2+3",
        "@SUM(A1:A2)",
        "\t=1+1",
        "\r=1+1",
        "  =1+1",  # some programs trim the spaces first
    ],
)
def test_a_csv_cell_never_starts_a_formula_and_json_keeps_the_text(text):
    json_part, csv_part = list_files("board_posts", [{"body": text}], DESC)

    table = list(csv.DictReader(io.StringIO(csv_part.content.decode("utf-8-sig"))))
    assert table[0]["body"] == "'" + text
    assert json.loads(json_part.content) == [{"body": text}]


def test_ordinary_text_and_numbers_stay_unchanged_in_csv():
    rows = [{"title": "a = b", "score": -3, "note": "Selam @herkes", "share": -0.5}]
    _, csv_part = list_files("x", rows, DESC)

    table = list(csv.DictReader(io.StringIO(csv_part.content.decode("utf-8-sig"))))
    assert table[0] == {"title": "a = b", "score": "-3", "note": "Selam @herkes", "share": "-0.5"}


async def test_a_second_export_within_24_hours_is_refused_before_the_password_check():
    credentials = Credentials()
    jobs = Jobs()
    export = service(Exporter(), credentials=credentials, jobs=jobs)
    await export.start(USER, PASSWORD)
    assert credentials.calls == 1

    with pytest.raises(ApiError) as err:
        await export.start(USER, PASSWORD)
    assert (err.value.status, err.value.code) == (429, "export_rate_limited")
    assert credentials.calls == 1  # Argon2id is not run again

    other = CurrentUser(id=uuid4(), role="owner", verified=True)
    await export.start(other, PASSWORD)  # the rule is for each user


async def test_the_job_store_has_the_last_word_on_two_starts_at_once():
    jobs = Jobs()
    jobs.block_on_start = True  # another start passed the first check a moment earlier
    with pytest.raises(ApiError) as err:
        await service(Exporter(), jobs=jobs).start(USER, PASSWORD)
    assert err.value.code == "export_rate_limited"


async def test_a_wrong_password_does_not_use_the_export_of_the_day():
    export = service(Exporter())
    with pytest.raises(ApiError):
        await export.start(USER, "wrong password!")
    await export.start(USER, PASSWORD)


def test_the_route_answers_429_for_a_second_export():
    route = Route(service(Exporter()))
    assert route.post({"password": PASSWORD}).status_code == 202
    resp = route.post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (429, "export_rate_limited")


async def test_files_over_the_size_limit_give_no_zip():
    big = json_file("board_posts.json", ["x" * 600], DESC)
    export = DataExportService(Credentials(), [Exporter(big)], max_content_bytes=500)
    with pytest.raises(ApiError) as err:
        await export.build(USER)
    assert (err.value.status, err.value.code) == (503, "export_too_large")


async def test_the_exporters_after_the_size_limit_do_not_run():
    big = json_file("board_posts.json", ["x" * 600], DESC)
    later = Exporter()
    export = DataExportService(Credentials(), [Exporter(big), later], max_content_bytes=500)
    with pytest.raises(ApiError) as err:
        await export.build(USER)
    assert err.value.code == "export_too_large"
    assert later.calls == []


class StreamedRows:
    """What ``AsyncSession.stream`` gives: rows that arrive one by one, and a close."""

    def __init__(self, rows):
        self.rows = rows
        self.read = 0
        self.closed = False

    def mappings(self):
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.read == len(self.rows):
            raise StopAsyncIteration
        self.read += 1
        return self.rows[self.read - 1]

    async def close(self):
        self.closed = True


class StreamingSession:
    def __init__(self, rows):
        self.result = StreamedRows(rows)

    async def stream(self, query, params):
        return self.result


async def test_the_budget_stops_reading_at_the_row_that_passes_the_limit():
    session = StreamingSession([{"body": "x" * 40, "n": None}] * 5)
    with budget(100), pytest.raises(ApiError) as err:
        await read_rows(session, text("SELECT 1"), {})
    assert (err.value.status, err.value.code) == (503, "export_too_large")
    assert session.result.read == 3  # 40 + 40 + 40 bytes: the third row passes 100
    assert session.result.closed


async def test_one_budget_counts_the_rows_of_every_query_and_counts_utf8_bytes():
    with budget(10):
        assert await read_rows(StreamingSession([{"t": "ğü"}]), text("SELECT 1"), {}) == [
            {"t": "ğü"}
        ]  # 4 bytes
        with pytest.raises(ApiError):
            await read_rows(StreamingSession([{"t": "abcdefg"}]), text("SELECT 1"), {})


async def test_without_a_budget_the_rows_are_not_limited():
    session = StreamingSession([{"body": "x" * 1000}] * 3)
    assert len(await read_rows(session, text("SELECT 1"), {})) == 3
    assert session.result.closed
