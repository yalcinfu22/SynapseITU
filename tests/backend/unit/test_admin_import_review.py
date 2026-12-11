import shutil
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.admin import import_status
from app.admin.api import active_admin
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]
IMPORT_HEAD = "b7448d687418f5615aaedcb2d68bd894f2358a57"
RUN_ID = UUID(int=50)
ADMIN = CurrentUser(UUID(int=51), "admin", True)
NOW = datetime.now(UTC)
RUN = {
    "id": RUN_ID,
    "started_at": NOW,
    "finished_at": NOW,
    "outcome": "failed",
    "succeeded_sources": 0,
    "failed_sources": 1,
}
SOURCE = {
    "source_key": "synthetic",
    "source_url": "https://source.example.test",
    "last_success_at": NOW,
    "status": "failed",
    "attempts": 4,
    "records_seen": 0,
    "records_changed": 0,
    "records_archived": 0,
    "error_reason": "HTTP 503",
    "started_at": NOW,
    "finished_at": NOW,
}


@pytest.fixture
def exact_router(monkeypatch):
    file = f"{IMPORT_HEAD}:backend/app/university_import/admin_api.py"
    git = shutil.which("git")
    if git is None:
        pytest.skip("The pinned importer-source test requires Git")
    source = subprocess.run([git, "show", file], cwd=ROOT, capture_output=True, check=False)
    if source.returncode:
        pytest.skip("PR #63 source commit is not available locally")
    module = ModuleType("reviewed_import_status")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(compile(source.stdout, file, "exec"), module.__dict__)
    monkeypatch.setattr(import_status, "import_module", lambda _: module)


class Rows:
    def __init__(self, values):
        self.values = values

    def mappings(self):
        return self

    def all(self):
        return self.values

    def one_or_none(self):
        return self.values[0] if self.values else None


class Connection:
    def __init__(self):
        self.requests = []
        self.fail = False

    @asynccontextmanager
    async def begin(self):
        yield

    async def connection(self):
        return self

    async def exec_driver_sql(self, query, args=None):
        self.requests.append((query.strip(), args))
        if query.startswith("SET"):
            return None
        assert query.lstrip().startswith("SELECT")
        if self.fail:
            raise SQLAlchemyError("synthetic value must not be logged or returned")
        return Rows([SOURCE if "JOIN import_sources" in query else RUN])


def test_real_router_uses_shared_auth_and_read_only_connection(exact_router, caplog):
    from fastapi import Depends

    database = Connection()

    @asynccontextmanager
    async def sessions():
        yield database

    app = create_app()
    router = import_status.review_import_router(sessions)
    app.include_router(router, dependencies=[Depends(active_admin)])
    base = "/admin/university-import/runs"
    with TestClient(app) as client:
        assert client.get(base).status_code == 401
        app.dependency_overrides[authenticate] = lambda: CurrentUser(ADMIN.id, "owner", True)
        assert client.get(base).status_code == 403
        app.dependency_overrides[authenticate] = lambda: CurrentUser(ADMIN.id, "admin", True, True)
        assert client.get(base).status_code == 403
        assert not database.requests
        app.dependency_overrides[authenticate] = lambda: ADMIN
        result = client.get(base, params={"limit": 6})
        assert result.headers["cache-control"] == "no-store"
        assert result.json()[0]["failed_sources"] == 1
        assert database.requests[0][0] == "SET TRANSACTION READ ONLY"
        assert database.requests[-1][1] == (6,)
        assert client.get(f"{base}/{RUN_ID}").json()["sources"][0]["error_reason"] == "HTTP 503"
        assert client.patch(f"{base}/{RUN_ID}", json={}).status_code == 405
        database.fail = True
        failure = client.get(base)
        assert failure.json()["error"]["code"] == "import_status_unavailable"
        assert "synthetic value" not in failure.text + caplog.text
        assert "Could not read university import report" in caplog.text
