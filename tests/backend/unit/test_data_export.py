"""The data export service, its zip file and its route (#140, first phase)."""

import asyncio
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

    async def password_hash(self, user_id):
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


def service(*exporters, credentials=None, transaction=None):
    kwargs = {"transaction": transaction} if transaction else {}
    return DataExportService(credentials or Credentials(), exporters, clock=lambda: NOW, **kwargs)


def unzip(content: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


async def test_the_zip_has_a_readme_and_the_files_of_every_exporter():
    account = json_file("account.json", {"email": "ayse@itu.edu.tr"}, DESC)
    posts = list_files("board_posts", [{"body": "Merhaba"}], DESC)
    archive = await service(Exporter(account), Exporter(*posts)).export(USER, PASSWORD)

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


async def test_a_wrong_password_exports_nothing():
    exporter = Exporter(json_file("account.json", {}, DESC))
    with pytest.raises(ApiError) as error:
        await service(exporter).export(USER, "wrong password!")
    assert (error.value.status, error.value.code) == (422, "invalid_password")
    assert [f.field for f in error.value.fields] == ["password"]
    assert exporter.calls == []


async def test_a_deleted_account_is_logged_out():
    with pytest.raises(ApiError) as error:
        await service(Exporter(), credentials=Credentials(None)).export(USER, PASSWORD)
    assert (error.value.status, error.value.code) == (401, "not_authenticated")


async def test_a_failing_exporter_gives_no_partial_zip_and_no_details():
    first = Exporter(json_file("account.json", {}, DESC))
    failing = Exporter(fail=RuntimeError("private diagnostic: connection to 10.0.0.5"))
    with pytest.raises(ApiError) as error:
        await service(first, failing).export(USER, PASSWORD)
    assert (error.value.status, error.value.code) == (503, "export_unavailable")
    assert "private diagnostic" not in str(error.value)
    assert error.value.__cause__ is None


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

    await service(Recording(), Recording(), transaction=Transaction).export(USER, PASSWORD)
    assert events == ["begin", "export", "export", "end"]


async def test_two_exporters_cannot_write_the_same_file():
    same = json_file("account.json", {}, DESC)
    with pytest.raises(RuntimeError):
        await service(Exporter(same), Exporter(same)).export(USER, PASSWORD)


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


# --- The route ---


class Route:
    def __init__(self, export_service=None, user: CurrentUser | None = USER):
        self.app = create_app(data_export_service=export_service)
        self.app.dependency_overrides[authenticate] = lambda: user
        self.client = TestClient(self.app)

    def post(self, body):
        return self.client.post("/data-exports", json=body)


def test_the_route_answers_with_the_zip_and_is_not_cached():
    files = Exporter(json_file("account.json", {"name": "Ayşe"}, DESC))
    resp = Route(service(files)).post({"password": PASSWORD})

    assert resp.status_code == 200, resp.text
    assert resp.headers["cache-control"] == "no-store"
    body = resp.json()
    assert body["filename"] == "synapseitu-data-2026-12-18.zip"
    assert body["content_type"] == "application/zip"
    content = unzip(base64.b64decode(body["content_base64"]))
    assert json.loads(content["account.json"]) == {"name": "Ayşe"}
    assert files.calls == [USER]


@pytest.mark.parametrize("role", ["student", "owner", "admin"])
def test_every_logged_in_role_can_export(role):
    user = CurrentUser(id=uuid4(), role=role, verified=False)
    assert Route(service(Exporter()), user).post({"password": PASSWORD}).status_code == 200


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


def test_without_storage_the_route_is_not_configured():
    resp = Route(None).post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (503, "not_configured")


async def test_a_user_without_data_still_gets_the_readme():
    files = unzip((await service(Exporter()).export(USER, PASSWORD)).content)
    assert set(files) == {"README.txt"}
    assert "Files:\n-\n" in files["README.txt"].decode()


# --- Review of #183: formula cells, one export at a time, size limit ---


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


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


async def test_a_second_export_within_the_pause_is_refused_before_the_password_check():
    clock = Clock()
    credentials = Credentials()
    export = DataExportService(credentials, [Exporter()], clock=clock)
    await export.export(USER, PASSWORD)

    credentials.stored = None  # a password check would now answer 401
    with pytest.raises(ApiError) as err:
        await export.export(USER, PASSWORD)
    assert (err.value.status, err.value.code) == (429, "export_rate_limited")

    other = CurrentUser(id=uuid4(), role="owner", verified=True)
    credentials.stored = HASH
    await export.export(other, PASSWORD)  # the pause is for each user

    clock.now = NOW + timedelta(minutes=1)
    await export.export(USER, PASSWORD)


async def test_a_wrong_password_does_not_start_the_pause():
    export = DataExportService(Credentials(), [Exporter()], clock=Clock())
    with pytest.raises(ApiError):
        await export.export(USER, "wrong password!")
    await export.export(USER, PASSWORD)


async def test_one_export_at_a_time_for_each_user():
    started, release = asyncio.Event(), asyncio.Event()

    class Slow:
        async def export(self, user):
            started.set()
            await release.wait()
            return []

    export = DataExportService(Credentials(), [Slow()], clock=Clock())
    first = asyncio.create_task(export.export(USER, PASSWORD))
    await started.wait()
    with pytest.raises(ApiError) as err:
        await export.export(USER, PASSWORD)
    assert err.value.code == "export_rate_limited"
    release.set()
    await first


async def test_files_over_the_size_limit_give_no_zip():
    big = json_file("board_posts.json", ["x" * 600], DESC)
    export = DataExportService(Credentials(), [Exporter(big)], clock=Clock(), max_content_bytes=500)
    with pytest.raises(ApiError) as err:
        await export.export(USER, PASSWORD)
    assert (err.value.status, err.value.code) == (503, "export_too_large")


def test_the_route_answers_429_for_a_second_export():
    route = Route(service(Exporter()))
    assert route.post({"password": PASSWORD}).status_code == 200
    resp = route.post({"password": PASSWORD})
    assert (resp.status_code, resp.json()["error"]["code"]) == (429, "export_rate_limited")


async def test_a_too_large_or_failed_export_also_starts_the_pause():
    big = json_file("board_posts.json", ["x" * 600], DESC)
    for exporter in (Exporter(big), Exporter(fail=RuntimeError("db down"))):
        export = DataExportService(Credentials(), [exporter], clock=Clock(), max_content_bytes=500)
        with pytest.raises(ApiError) as err:
            await export.export(USER, PASSWORD)
        assert err.value.status == 503
        with pytest.raises(ApiError) as err:  # repeating it at once does no work again
            await export.export(USER, PASSWORD)
        assert err.value.code == "export_rate_limited"
        assert len(exporter.calls) == 1


async def test_the_exporters_after_the_size_limit_do_not_run():
    big = json_file("board_posts.json", ["x" * 600], DESC)
    later = Exporter()
    export = DataExportService(
        Credentials(), [Exporter(big), later], clock=Clock(), max_content_bytes=500
    )
    with pytest.raises(ApiError) as err:
        await export.export(USER, PASSWORD)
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
