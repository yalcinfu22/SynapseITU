"""UC-25 / E07: real sessions and university-import status in the running app."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from postgres import drop_database, new_database, query, requires_postgres, url

from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.main import create_app

pytestmark = requires_postgres
RUNS = "/admin/university-import/runs"
UI = "http://localhost:3000"
PASSWORD = "synthetic administrator password"
SETTINGS = AuthSettings.from_env(
    {
        "AUTH_SIGNING_KEY": "k" * 32,
        "AUTH_ISSUER": "synapseitu",
        "AUTH_AUDIENCE": "synapseitu-api",
        "AUTH_BROWSER_ORIGIN": UI,
        "AUTH_LOCAL_DEVELOPMENT": "true",
    }
)


def test_import_status_reads_real_reports_and_denies_non_admins():
    name = new_database()
    try:
        password_hash = hash_password(PASSWORD)
        for role in ("admin", "student", "owner"):
            query(
                name,
                "INSERT INTO users (id,email,name,password_hash,role,verified_at)"
                " VALUES ($1,$2,'Synthetic account',$3,$4,now())",
                uuid4(),
                f"{role}@demo.edu",
                password_hash,
                role,
            )
        institution, source, good_source, run, older = (uuid4() for _ in range(5))
        last_success = datetime(2026, 12, 18, tzinfo=UTC)
        query(
            name,
            "INSERT INTO institutions (id,name) VALUES ($1,'Synthetic university')",
            institution,
        )
        for source_id, key in ((source, "dummy-failing"), (good_source, "dummy-good")):
            query(
                name,
                "INSERT INTO import_sources"
                " (id,institution_id,source_key,source_type,base_url,last_success_at,external_university_id)"
                " VALUES ($1,$2,$3,'dummy_api','http://dummy-university:8000',$4,'dummy')",
                source_id,
                institution,
                key,
                last_success,
            )
        query(
            name,
            "INSERT INTO import_runs (id,started_at,finished_at,outcome)"
            " VALUES ($1,now(),now(),'partial'),($2,$3,$3,'succeeded')",
            run,
            older,
            last_success,
        )
        query(
            name,
            "INSERT INTO import_source_runs (run_id,source_id,status,attempts,error_reason)"
            " VALUES ($1,$2,'failed',4,'HTTP 503'),($1,$3,'succeeded',1,NULL)",
            run,
            source,
            good_source,
        )

        app = create_app(database_url=url(name), auth=SETTINGS)

        with TestClient(app, base_url="http://localhost:8000") as client:
            assert client.get(RUNS).status_code == 401

            def login(role):
                response = client.post(
                    "/auth/sessions",
                    json={"email": f"{role}@demo.edu", "password": PASSWORD},
                    headers={"Origin": UI, "X-Synapse-Request": "browser"},
                )
                assert response.status_code == 201, response.text
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            for role in ("student", "owner"):
                headers = login(role)
                for path in (RUNS, f"{RUNS}/{run}"):
                    assert client.get(path, headers=headers).status_code == 403

            headers = login("admin")
            response = client.get(RUNS, headers=headers)
            assert response.status_code == 200, response.text
            assert response.headers["cache-control"] == "no-store"
            summaries = response.json()
            assert [item["id"] for item in summaries] == [str(run), str(older)]
            assert summaries[0]["failed_sources"] == summaries[0]["succeeded_sources"] == 1
            assert len(client.get(RUNS, params={"limit": 1}, headers=headers).json()) == 1
            detail = client.get(f"{RUNS}/{run}", headers=headers)
            assert detail.status_code == 200, detail.text
            failed = detail.json()["sources"][0]
            assert failed["source_key"] == "dummy-failing"
            assert failed["error_reason"] == "HTTP 503" and failed["attempts"] == 4
            assert failed["source_url"] == "http://dummy-university:8000"
            assert datetime.fromisoformat(failed["last_success_at"]) == last_success
            assert client.get(f"{RUNS}/{uuid4()}", headers=headers).status_code == 404
            query(name, "UPDATE users SET suspended_at=now() WHERE role='admin'")
            denied = client.get(RUNS, headers=headers)
            assert denied.status_code in (401, 403)
        assert query(name, "SELECT count(*) AS n FROM import_runs")[0]["n"] == 2
        assert query(name, "SELECT count(*) AS n FROM import_source_runs")[0]["n"] == 2
    finally:
        drop_database(name)
